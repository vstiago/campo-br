// @ts-check
/**
 * Runtime compartilhado de Service Worker para PWAs do Ecossistema Aberto BR.
 * Script clássico compatível com `importScripts("./vendor/ecobr/sw-runtime.js")`.
 *
 * REGRA DE SEGURANÇA COMPARTILHADA DE DOMÍNIO (`vstiago.github.io`):
 * `cachePrefix` é obrigatório e deve terminar com "-" (ex.: "estudante-br-"),
 * garantindo que nenhum aplicativo apague caches de irmãos na mesma origem.
 */

/**
 * @typedef {object} SwExtendableEvent
 * @property {(promise: Promise<unknown>) => void} waitUntil
 */

/**
 * @typedef {object} SwFetchEvent
 * @property {Request} request
 * @property {(response: Response | Promise<Response>) => void} respondWith
 * @property {(promise: Promise<unknown>) => void} [waitUntil]
 */

/**
 * @typedef {object} SwRuntimeCacheRule
 * @property {string} cacheName
 * @property {(pathname: string) => boolean} match
 */

/**
 * @typedef {object} SwRegisterOptions
 * @property {string} cachePrefix
 * @property {string} cacheName
 * @property {readonly string[]} [precacheUrls]
 * @property {readonly string[]} [extraKeepCaches]
 * @property {readonly string[]} [bypassPathPrefixes]
 * @property {readonly SwRuntimeCacheRule[]} [runtimeCaches]
 * @property {boolean} [offlineRedirectSingleSlug]
 * @property {((url: URL, request: Request) => boolean) | null} [networkFirstMatcher]
 */

/**
 * @typedef {object} SwGlobalScope
 * @property {{ origin: string, href?: string }} location
 * @property {{ scope: string }} registration
 * @property {() => Promise<void>} skipWaiting
 * @property {{ claim: () => Promise<void> }} clients
 * @property {((type: "install" | "activate", listener: (event: SwExtendableEvent) => void) => void) & ((type: "fetch", listener: (event: SwFetchEvent) => void) => void)} addEventListener
 * @property {EcoBrSwApi} [EcoBrSw]
 */

/**
 * @typedef {object} EcoBrSwApi
 * @property {(swScope: SwGlobalScope, config: SwRegisterOptions) => void} registerServiceWorker
 */

(function (globalScope) {
  "use strict";

  /**
   * @param {SwRegisterOptions} config
   * @returns {void}
   */
  function validateConfig(config) {
    if (!config || typeof config !== "object") {
      throw new Error("EcoBrSw: configuração do Service Worker é obrigatória.");
    }
    var cachePrefix = config.cachePrefix;
    var cacheName = config.cacheName;
    if (typeof cachePrefix !== "string" || !cachePrefix || !cachePrefix.endsWith("-")) {
      throw new Error(
        "EcoBrSw: cachePrefix obrigatório e deve terminar com '-' (ex.: 'meu-app-').",
      );
    }
    if (typeof cacheName !== "string" || !cacheName.startsWith(cachePrefix)) {
      throw new Error(
        "EcoBrSw: cacheName ('" + cacheName + "') deve iniciar com cachePrefix ('" + cachePrefix + "').",
      );
    }
  }

  /**
   * @param {SwGlobalScope} swScope
   * @param {SwRegisterOptions} config
   * @returns {void}
   */
  function registerServiceWorker(swScope, config) {
    validateConfig(config);

    var cachePrefix = config.cachePrefix;
    var cacheName = config.cacheName;
    var precacheUrls = Array.isArray(config.precacheUrls) ? config.precacheUrls : [];
    var extraKeepCaches = Array.isArray(config.extraKeepCaches) ? config.extraKeepCaches : [];
    var bypassPathPrefixes = Array.isArray(config.bypassPathPrefixes)
      ? config.bypassPathPrefixes
      : [];
    var runtimeCaches = Array.isArray(config.runtimeCaches) ? config.runtimeCaches : [];
    var offlineRedirectSingleSlug = Boolean(config.offlineRedirectSingleSlug);
    var networkFirstMatcher =
      typeof config.networkFirstMatcher === "function" ? config.networkFirstMatcher : null;

    var keepSet = new Set([cacheName].concat(extraKeepCaches));

    swScope.addEventListener("install", function (event) {
      event.waitUntil(
        caches
          .open(cacheName)
          .then(function (cache) {
            return Promise.all(
              precacheUrls.map(function (assetUrl) {
                var req = new Request(assetUrl, { cache: "reload" });
                return fetch(req).then(function (resp) {
                  if (!resp || !resp.ok) {
                    throw new Error(
                      "EcoBrSw: falha no precache (" +
                        (resp ? resp.status : "rede") +
                        ") para " +
                        assetUrl,
                    );
                  }
                  return cache.put(assetUrl, resp);
                });
              }),
            );
          })
          .then(function () {
            return swScope.skipWaiting();
          }),
      );
    });

    swScope.addEventListener("activate", function (event) {
      event.waitUntil(
        caches
          .keys()
          .then(function (keys) {
            return Promise.all(
              keys
                .filter(function (k) {
                  return k.startsWith(cachePrefix) && !keepSet.has(k);
                })
                .map(function (k) {
                  return caches.delete(k);
                }),
            );
          })
          .then(function () {
            return swScope.clients.claim();
          }),
      );
    });

    /**
     * @param {string} pathname
     * @returns {string | null}
     */
    function matchRuntimeCache(pathname) {
      for (var i = 0; i < runtimeCaches.length; i += 1) {
        var rule = runtimeCaches[i];
        if (!rule || !rule.cacheName || typeof rule.match !== "function") continue;
        if (rule.match(pathname)) return rule.cacheName;
      }
      return null;
    }

    /**
     * @param {string} pathname
     * @param {string} prefix
     * @returns {boolean}
     */
    function matchesBypassPrefix(pathname, prefix) {
      if (!prefix) return false;
      var cleaned = String(prefix).replace(/^\.\//, "");
      var norm = cleaned.startsWith("/") ? cleaned : "/" + cleaned;
      if (norm.endsWith("/")) {
        return pathname.includes(norm);
      }
      return (
        pathname === norm ||
        pathname.endsWith(norm) ||
        pathname.includes(norm + "/")
      );
    }

    /**
     * @param {SwFetchEvent} event
     * @param {string} targetCacheName
     * @param {string} cacheKey
     * @param {Response} respClone
     * @returns {void}
     */
    function persistCachePut(event, targetCacheName, cacheKey, respClone) {
      var putPromise = caches
        .open(targetCacheName)
        .then(function (cache) {
          return cache.put(cacheKey, respClone);
        })
        .catch(function () {});
      if (event && typeof event.waitUntil === "function") {
        event.waitUntil(putPromise);
      }
    }

    /**
     * @param {URL} url
     * @returns {Promise<Response>}
     */
    function offlineNavigationFallback(url) {
      if (offlineRedirectSingleSlug) {
        var scopeUrl = swScope.registration.scope;
        var scopePath = new URL(scopeUrl).pathname;
        var relPath = url.pathname.startsWith(scopePath)
          ? url.pathname.slice(scopePath.length)
          : url.pathname.replace(/^\/+/, "");
        relPath = relPath.replace(/(?:^|\/)index\.html$/i, "");
        var segs = relPath.split("/").filter(Boolean);
        if (segs.length === 1 && !segs[0].includes(".")) {
          var targetUrl = new URL("./#" + segs[0], scopeUrl).href;
          return Promise.resolve(Response.redirect(targetUrl, 302));
        }
      }
      return caches.open(cacheName).then(function (cache) {
        return cache.match("./index.html", { ignoreSearch: true }).then(function (hit) {
          if (hit) return hit;
          return cache.match("./", { ignoreSearch: true }).then(function (rootHit) {
            return rootHit || Response.error();
          });
        });
      });
    }

    swScope.addEventListener("fetch", function (event) {
      var request = event.request;
      if (!request || request.method !== "GET") return;

      var url = new URL(request.url);
      if (url.origin !== swScope.location.origin) return;

      for (var i = 0; i < bypassPathPrefixes.length; i += 1) {
        if (matchesBypassPrefix(url.pathname, bypassPathPrefixes[i])) return;
      }

      var targetCache = matchRuntimeCache(url.pathname) || cacheName;
      var canonicalKey = url.origin + url.pathname;
      var useNetworkFirst =
        request.mode === "navigate" ||
        (networkFirstMatcher ? networkFirstMatcher(url, request) : true);

      if (useNetworkFirst) {
        event.respondWith(
          fetch(request, { cache: "no-cache" })
            .then(function (networkResp) {
              if (networkResp && networkResp.ok) {
                persistCachePut(event, targetCache, canonicalKey, networkResp.clone());
              }
              return networkResp;
            })
            .catch(function () {
              return caches.open(targetCache).then(function (cache) {
                return cache.match(canonicalKey, { ignoreSearch: true }).then(function (cached) {
                  if (cached) return cached;
                  return cache.match(request, { ignoreSearch: true }).then(function (reqCached) {
                    if (reqCached) return reqCached;
                    if (request.mode === "navigate") {
                      return offlineNavigationFallback(url);
                    }
                    return Response.error();
                  });
                });
              });
            }),
        );
        return;
      }

      event.respondWith(
        caches.open(targetCache).then(function (cache) {
          return cache.match(canonicalKey, { ignoreSearch: true }).then(function (cached) {
            var revalidatePromise = fetch(request)
              .then(function (networkResp) {
                if (networkResp && networkResp.ok) {
                  return cache
                    .put(canonicalKey, networkResp.clone())
                    .catch(function () {})
                    .then(function () {
                      return networkResp;
                    });
                }
                return networkResp;
              })
              .catch(function () {
                return cached || Response.error();
              });
            if (cached && typeof event.waitUntil === "function") {
              event.waitUntil(revalidatePromise);
            }
            return cached || revalidatePromise;
          });
        }),
      );
    });
  }

  globalScope.EcoBrSw = {
    registerServiceWorker: registerServiceWorker,
  };
})(/** @type {SwGlobalScope} */ (/** @type {unknown} */ (self)));
