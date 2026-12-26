importScripts("./vendor/ecobr/sw-runtime.js");

const CACHE_NAME = "campo-br-v0.1.1-4";
const ZARC_CACHE_NAME = "campo-br-zarc-runtime";
const PNCP_CACHE_NAME = "campo-br-pncp-runtime";
const VTN_CACHE_NAME = "campo-br-vtn-runtime";
const SISSER_CACHE_NAME = "campo-br-sisser-runtime";

const PRECACHE_URLS = [
  "./",
  "./index.html",
  "./styles.css",
  "./manifest.webmanifest",
  "./icons/icon.svg",
  "./icons/icon-192.png",
  "./icons/icon-512.png",
  "./icons/icon-maskable-512.png",
  "./vendor/ecobr/tokens.css",
  "./vendor/ecobr/components.css",
  "./vendor/ecobr/theme-init.js",
  "./vendor/ecobr/prefs.js",
  "./vendor/ecobr/eco-shell.js",
  "./vendor/ecobr/qrcode.js",
  "./vendor/ecobr/pii-guard.js",
  "./vendor/ecobr/decimal-math.js",
  "./vendor/ecobr/share-state-core.js",
  "./vendor/ecobr/share-card.js",
  "./vendor/ecobr/report-core.js",
  "./vendor/ecobr/shared-state-core.js",
  "./vendor/ecobr/compare-core.js",
  "./vendor/ecobr/webmcp-core.js",
  "./vendor/ecobr/sw-runtime.js",
  "./vendor/ecobr/ecosystem.json",
  "./js/money.js",
  "./js/pii.js",
  "./js/terra-itr.js",
  "./js/funrural.js",
  "./js/reforma-rural.js",
  "./js/credito-safra.js",
  "./js/zarc.js",
  "./js/raio-x.js",
  "./js/irpf-lcdpr.js",
  "./js/calendario-campo.js",
  "./js/segurado-especial.js",
  "./js/trabalho-rural.js",
  "./js/pnae-paa.js",
  "./js/catalogs.js",
  "./js/webmcp.js",
  "./js/app.js",
  "./data/params.json",
  "./data/municipios-manifest.json",
  "./data/municipios-agro.json.gz",
  "./data/zarc/zarc-manifest.json",
  "./data/pncp/pncp-manifest.json",
  "./data/vtn/vtn-manifest.json",
  "./data/sisser/sisser-manifest.json",
];

function isZarcShardRequest(pathname) {
  return pathname.includes("/data/zarc/zarc-") && pathname.endsWith(".json.gz");
}

function isPncpShardRequest(pathname) {
  return pathname.includes("/data/pncp/pncp-") && pathname.endsWith(".json.gz");
}

function isVtnShardRequest(pathname) {
  return pathname.endsWith("/data/vtn/vtn-referencia.json.gz");
}

function isSisserShardRequest(pathname) {
  return pathname.endsWith("/data/sisser/sisser-resumo.json.gz");
}

self.EcoBrSw.registerServiceWorker(self, {
  cachePrefix: "campo-br-",
  cacheName: CACHE_NAME,
  extraKeepCaches: [ZARC_CACHE_NAME, PNCP_CACHE_NAME, VTN_CACHE_NAME, SISSER_CACHE_NAME],
  precacheUrls: PRECACHE_URLS,
  runtimeCaches: [
    { cacheName: ZARC_CACHE_NAME, match: isZarcShardRequest },
    { cacheName: PNCP_CACHE_NAME, match: isPncpShardRequest },
    { cacheName: VTN_CACHE_NAME, match: isVtnShardRequest },
    { cacheName: SISSER_CACHE_NAME, match: isSisserShardRequest },
  ],
  offlineRedirectSingleSlug: true,
  networkFirstMatcher: (url) => {
    const p = url.pathname;
    return (
      p.endsWith("/") ||
      p.endsWith("/index.html") ||
      p.endsWith("/styles.css") ||
      p.includes("/js/") ||
      p.includes("/vendor/ecobr/") ||
      p.endsWith("/data/params.json") ||
      p.endsWith("/data/municipios-manifest.json") ||
      p.endsWith("/data/zarc/zarc-manifest.json") ||
      p.endsWith("/data/pncp/pncp-manifest.json") ||
      p.endsWith("/data/vtn/vtn-manifest.json") ||
      p.endsWith("/data/sisser/sisser-manifest.json")
    );
  },
});
