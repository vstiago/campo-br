importScripts("./vendor/ecobr/sw-runtime.js");

const CACHE_NAME = "campo-br-v0.7.0-7";
const ZARC_CACHE_NAME = "campo-br-zarc-runtime";
const PNCP_CACHE_NAME = "campo-br-pncp-runtime";
const VTN_CACHE_NAME = "campo-br-vtn-runtime";
const SISSER_CACHE_NAME = "campo-br-sisser-runtime";
const CULTIVARES_CACHE_NAME = "campo-br-cultivares-runtime";

const VALID_UFS = [
  "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
  "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
];

// Impede o SW de gravar shards ZARC/PNCP/VTN/SISSER/Cultivares antes da verificação SHA-256 em catalogs.js.
const VERIFIED_DATA_BYPASS_PATHS = [
  ...VALID_UFS.map((uf) => `./data/zarc/zarc-${uf}.json.gz`),
  ...VALID_UFS.map((uf) => `./data/pncp/pncp-${uf}.json.gz`),
  "./data/vtn/vtn-referencia.json.gz",
  "./data/sisser/sisser-resumo.json.gz",
  "./data/cultivares/cultivares-resumo.json.gz",
];

const PRECACHE_URLS = [
  "./",
  "./index.html",
  "./styles.css",
  "./manifest.webmanifest",
  "./favicon.ico",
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
  "./vendor/ecobr/catalog-loader.js",
  "./vendor/ecobr/text-params.js",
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
  "./js/pgpm-pgpaf.js",
  "./js/contratos-agrarios.js",
  "./js/pf-vs-pj-rural.js",
  "./js/renegociacao-credito.js",
  "./js/romaneio-graos.js",
  "./js/pecuaria.js",
  "./js/campo-util.js",
  "./js/energia-irrigacao.js",
  "./js/delta-t-clima.js",
  "./js/catalogs.js",
  "./js/ui-formatters.js",
  "./js/catalog-ui.js",
  "./js/session-share.js",
  "./js/reactive-shell.js",
  "./js/panel-enhancer.js",
  "./js/webmcp.js",
  "./js/app.js",
  "./data/params.json",
  "./data/municipios-manifest.json",
  "./data/municipios-agro.json.gz",
  "./data/zarc/zarc-manifest.json",
  "./data/pncp/pncp-manifest.json",
  "./data/vtn/vtn-manifest.json",
  "./data/sisser/sisser-manifest.json",
  "./data/cultivares/cultivares-manifest.json",
];

self.EcoBrSw.registerServiceWorker(self, {
  cachePrefix: "campo-br-",
  cacheName: CACHE_NAME,
  extraKeepCaches: [
    ZARC_CACHE_NAME,
    PNCP_CACHE_NAME,
    VTN_CACHE_NAME,
    SISSER_CACHE_NAME,
    CULTIVARES_CACHE_NAME,
  ],
  bypassPathPrefixes: VERIFIED_DATA_BYPASS_PATHS,
  precacheUrls: PRECACHE_URLS,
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
      p.endsWith("/data/sisser/sisser-manifest.json") ||
      p.endsWith("/data/cultivares/cultivares-manifest.json")
    );
  },
});
