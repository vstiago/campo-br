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
    assert '"./data/zarc/"' in sw_text
    assert "bypassPathPrefixes: VERIFIED_DATA_BYPASS_PATHS" in sw_text
    assert "ZARC_CACHE_NAME" in sw_text

    # Executa o sw.js em Node com fake EcoBrSw para confirmar bypass estático das 5 pastas.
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
      bypassPrefixes: capturedConfig?.bypassPathPrefixes ?? [],
      keepsZarcCache: capturedConfig?.extraKeepCaches?.includes("campo-br-zarc-runtime"),
      keepsSicorCache: capturedConfig?.extraKeepCaches?.includes("campo-br-sicor-runtime"),
      precachesZarcManifest: capturedConfig?.precacheUrls?.includes(
        "./data/zarc/zarc-manifest.json",
      ),
      precachesSicorManifest: capturedConfig?.precacheUrls?.includes(
        "./data/sicor/sicor-manifest.json",
      ),
    }));
    """
    out = _run_node(js_code, {})
    assert out["hasRuntimeCaches"] is False
    assert out["bypassPrefixes"] == [
        "./data/zarc/",
        "./data/pncp/",
        "./data/vtn/",
        "./data/sisser/",
        "./data/cultivares/",
        "./data/sicor/",
    ]
    assert out["keepsZarcCache"] is True
    assert out["keepsSicorCache"] is True
    assert out["precachesZarcManifest"] is False
    assert out["precachesSicorManifest"] is False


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
    assert "SHA-256 divergente" in str(out["prError"])

    fetch_calls = out["fetchCalls"]
    assert isinstance(fetch_calls, list)
    mt_calls = [c for c in fetch_calls if str(c["url"]).endswith("zarc-MT.json.gz")]
    pr_calls = [c for c in fetch_calls if str(c["url"]).endswith("zarc-PR.json.gz")]
    assert len(mt_calls) == 1 and mt_calls[0]["cache"] == "no-store"
    assert len(pr_calls) == 1 and pr_calls[0]["cache"] == "no-store"


def test_manifest_network_first_and_offline_reload() -> None:
    mt_payload = json.dumps({"uf": "MT", "row_count": 1, "rows": []}).encode("utf-8")
    mt_gz = gzip.compress(mt_payload, compresslevel=9, mtime=0)
    mt_sha = hashlib.sha256(mt_gz).hexdigest().lower()
    manifest = {
        "schema_version": "1.0",
        "ufs": {
            "MT": {
                "filename": "zarc-MT.json.gz",
                "sha256": mt_sha,
                "size_bytes": len(mt_gz),
                "row_count": 1,
            }
        },
    }

    js_code = """
    import fs from "node:fs";
    const payload = JSON.parse(fs.readFileSync(0, "utf8"));
    const mtBytes = new Uint8Array(payload.mtBytes);

    const stores = new Map();
    globalThis.caches = {
      async open(name) {
        if (!stores.has(name)) stores.set(name, new Map());
        const bucket = stores.get(name);
        return {
          async match(key) {
            const entry = bucket.get(String(key));
            return entry ? entry.clone() : undefined;
          },
          async put(key, resp) {
            bucket.set(String(key), resp);
          },
        };
      },
    };

    const onlineManifestCalls = [];
    globalThis.fetch = async (url, init) => {
      const u = String(url);
      if (u.endsWith("zarc-manifest.json")) {
        onlineManifestCalls.push({ url: u, cache: init?.cache ?? null });
        return new Response(JSON.stringify(payload.manifest), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (u.endsWith("zarc-MT.json.gz")) {
        return new Response(mtBytes, { status: 200 });
      }
      return new Response("", { status: 404 });
    };

    const mod1 = await import("./web/js/catalogs.js?online=1");
    const onlineShard = await mod1.loadZarcShardForUf("MT");

    // Simulate full page reload offline (fresh module instance + fetch rejects)
    globalThis.fetch = async () => {
      throw new TypeError("Failed to fetch");
    };
    const mod2 = await import("./web/js/catalogs.js?offline=2");
    const cachedFlag = await mod2.isZarcUfCached("MT");
    const offlineShard = await mod2.loadZarcShardForUf("MT");

    console.log(JSON.stringify({
      onlineManifestCalls,
      onlineShard,
      cachedFlag,
      offlineShard,
      zarcCacheKeys: [...(stores.get("campo-br-zarc-runtime")?.keys() ?? [])],
    }));
    """
    out = _run_node(js_code, {"manifest": manifest, "mtBytes": list(mt_gz)})
    calls = out["onlineManifestCalls"]
    assert isinstance(calls, list) and len(calls) == 1
    assert calls[0]["cache"] == "no-cache"
    assert out["onlineShard"] == {"uf": "MT", "row_count": 1, "rows": []}
    assert out["cachedFlag"] is True
    assert out["offlineShard"] == {"uf": "MT", "row_count": 1, "rows": []}
    raw_keys = out["zarcCacheKeys"]
    assert isinstance(raw_keys, list)
    keys = [str(k) for k in raw_keys]
    assert any(k.endswith("zarc-manifest.json") for k in keys)
    assert any(k.endswith("zarc-MT.json.gz") for k in keys)


def test_vtn_offline_reload_and_no_fallback_on_404_or_invalid_json() -> None:
    vtn_payload = json.dumps({"uf": "MT", "ano": 2026, "rows": []}).encode("utf-8")
    vtn_gz = gzip.compress(vtn_payload, compresslevel=9, mtime=0)
    vtn_sha = hashlib.sha256(vtn_gz).hexdigest().lower()
    manifest = {
        "status": "ok",
        "filename": "vtn-referencia.json.gz",
        "sha256": vtn_sha,
        "size_bytes": len(vtn_gz),
    }

    js_code = """
    import assert from "node:assert/strict";
    import fs from "node:fs";
    const payload = JSON.parse(fs.readFileSync(0, "utf8"));
    const vtnBytes = new Uint8Array(payload.vtnBytes);

    const stores = new Map();
    globalThis.caches = {
      async open(name) {
        if (!stores.has(name)) stores.set(name, new Map());
        const bucket = stores.get(name);
        return {
          async match(key) {
            const entry = bucket.get(String(key));
            return entry ? entry.clone() : undefined;
          },
          async put(key, resp) {
            bucket.set(String(key), resp);
          },
        };
      },
    };

    globalThis.fetch = async (url) => {
      const u = String(url);
      if (u.endsWith("vtn-manifest.json")) {
        return new Response(JSON.stringify(payload.manifest), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (u.endsWith("vtn-referencia.json.gz")) {
        return new Response(vtnBytes, { status: 200 });
      }
      return new Response("", { status: 404 });
    };

    const m1 = await import("./web/js/catalogs.js?vtn=1");
    const online = await m1.loadVtnReferencia();
    assert.deepEqual(online.data, { uf: "MT", ano: 2026, rows: [] });

    // Offline (TypeError) falls back to Cache API
    globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
    const m2 = await import("./web/js/catalogs.js?vtn=2");
    const offline = await m2.loadVtnReferencia();
    assert.deepEqual(offline.data, { uf: "MT", ano: 2026, rows: [] });

    // HTTP 503 falls back to Cache API
    globalThis.fetch = async () => new Response("err", { status: 503 });
    const m3 = await import("./web/js/catalogs.js?vtn=3");
    const on503 = await m3.loadVtnReferencia();
    assert.deepEqual(on503.data, { uf: "MT", ano: 2026, rows: [] });

    // HTTP 404 must NOT be masked by cached manifest
    globalThis.fetch = async () => new Response("nope", { status: 404 });
    const m4 = await import("./web/js/catalogs.js?vtn=4");
    await assert.rejects(() => m4.loadVtnReferencia(), /HTTP 404/);

    // HTTP 200 invalid JSON must NOT be masked by cached manifest
    globalThis.fetch = async () => new Response("{bad-json", { status: 200 });
    const m5 = await import("./web/js/catalogs.js?vtn=5");
    await assert.rejects(() => m5.loadVtnReferencia(), SyntaxError);

    // HTTP 200 non-object JSON must NOT be masked by cached manifest
    globalThis.fetch = async () => new Response("[]", { status: 200 });
    const m6 = await import("./web/js/catalogs.js?vtn=6");
    await assert.rejects(() => m6.loadVtnReferencia(), /esperado objeto JSON/);

    console.log(JSON.stringify({ ok: true }));
    """
    out = _run_node(js_code, {"manifest": manifest, "vtnBytes": list(vtn_gz)})
    assert out == {"ok": True}


def test_sicor_resumo_corrupted_cache_retries_no_store_and_fails_closed() -> None:
    payload = json.dumps({"ifs": {"1": ["Banco do Brasil S.A.", "banco_publico"]}}).encode("utf-8")
    gz_bytes = gzip.compress(payload, compresslevel=9, mtime=0)
    sha = hashlib.sha256(gz_bytes).hexdigest().lower()
    manifest = {
        "schema_version": "campo-br-sicor-v1",
        "status": "ok",
        "filename": "sicor-resumo.json.gz",
        "sha256": sha,
        "size_bytes": len(gz_bytes),
        "uncompressed_size_bytes": len(payload),
    }
    js_code = """
    import assert from "node:assert/strict";
    import fs from "node:fs";

    const { manifest, goodBytes } = JSON.parse(fs.readFileSync(0, "utf8"));
    const goodArr = new Uint8Array(goodBytes);
    const badArr = new Uint8Array(goodArr);
    badArr[badArr.length - 1] ^= 0xff;

    const cacheStore = new Map();
    const fetchCalls = [];
    let serveCorrupted = false;

    globalThis.caches = {
      async open(name) {
        return {
          async match(key) {
            const k = `${name}|${String(key)}`;
            if (cacheStore.has(k)) return cacheStore.get(k).clone();
            if (String(key).endsWith("sicor-resumo.json.gz")) {
              return new Response(badArr, { status: 200 });
            }
            return undefined;
          },
          async put(key, resp) {
            cacheStore.set(`${name}|${String(key)}`, resp.clone());
          },
        };
      },
    };

    globalThis.fetch = async (url, init) => {
      const u = String(url);
      fetchCalls.push({ url: u, cache: init?.cache ?? null });
      if (u.endsWith("sicor-manifest.json")) {
        return new Response(JSON.stringify(manifest), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (u.endsWith("sicor-resumo.json.gz")) {
        return new Response(serveCorrupted ? badArr : goodArr, { status: 200 });
      }
      return new Response("", { status: 404 });
    };

    const m1 = await import("./web/js/catalogs.js?sicor=1");
    const recovered = await m1.loadSicorResumo();
    assert.deepEqual(recovered.data, { ifs: { "1": ["Banco do Brasil S.A.", "banco_publico"] } });
    const dataCalls = fetchCalls.filter((c) => c.url.endsWith("sicor-resumo.json.gz"));
    assert.equal(dataCalls.length, 1);
    assert.equal(dataCalls[0].cache, "no-store");

    // Se a rede também entregar bytes corrompidos, deve falhar fechado (SHA-256)
    cacheStore.clear();
    serveCorrupted = true;
    const m2 = await import("./web/js/catalogs.js?sicor=2");
    await assert.rejects(() => m2.loadSicorResumo(), /SHA-256|Integridade/i);

    console.log(JSON.stringify({ ok: true }));
    """
    out = _run_node(js_code, {"manifest": manifest, "goodBytes": list(gz_bytes)})
    assert out == {"ok": True}


def test_sicor_resumo_aguardando_coleta_and_tampered_filename() -> None:
    js_code = """
    import assert from "node:assert/strict";

    // Caso 1: aguardando_coleta retorna {} sem baixar .json.gz
    let dataFetched = false;
    globalThis.caches = undefined;
    globalThis.fetch = async (url) => {
      const u = String(url);
      if (u.endsWith("sicor-manifest.json")) {
        return new Response(
          JSON.stringify({ status: "aguardando_coleta", filename: "sicor-resumo.json.gz" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      dataFetched = true;
      return new Response("", { status: 404 });
    };
    const m1 = await import("./web/js/catalogs.js?sicor_wait=1");
    const waiting = await m1.loadSicorResumo();
    assert.deepEqual(waiting.data, {});
    assert.equal(dataFetched, false);

    // Caso 2: filename adulterado rejeitado sem ecoar o nome adulterado
    globalThis.fetch = async (url) => {
      const u = String(url);
      if (u.endsWith("sicor-manifest.json")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            filename: "../evil.json.gz",
            sha256: "0".repeat(64),
            size_bytes: 10,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("", { status: 404 });
    };
    const m2 = await import("./web/js/catalogs.js?sicor_evil=1");
    let errMsg = "";
    try {
      await m2.loadSicorResumo();
      assert.fail("Deveria rejeitar filename adulterado");
    } catch (err) {
      errMsg = String(err?.message ?? err);
    }
    assert.equal(errMsg, "Nome de arquivo SICOR inválido no manifesto.");
    assert.equal(errMsg.includes("evil"), false);

    console.log(JSON.stringify({ ok: true }));
    """
    out = _run_node(js_code, {})
    assert out == {"ok": True}
