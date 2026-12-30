/**
 * Aplicação PWA offline-first do `campo-br`.
 * Construção 100% segura de DOM via `createElement` + `textContent` (sem `innerHTML` com dados).
 */

import {
  createCommandPalette,
  renderEcoMicroBar,
} from "../vendor/ecobr/eco-shell.js";
import { initEcoPrefs } from "../vendor/ecobr/prefs.js";
import { createQrSvgElement } from "../vendor/ecobr/qrcode.js";
import {
  HUB_CATEGORIES,
  HUB_TOOLS,
  HUB_TRIAGE_SHORTCUTS,
  buildCommandPaletteItems,
  filterHubTools,
  getCompanionEcosystemLinks,
  resolveLegacyHash,
} from "./catalog-ui.js";
import {
  createCampoSessionStore,
  decodeToolShareHash,
  renderSessionSyncBar,
} from "./session-share.js";
import {
  APP_ROOT_URL,
  fetchOpenMeteoCentroid72h,
  isZarcUfCached,
  loadCultivaresResumo,
  loadMunicipiosCatalog,
  loadParamsPayload,
  loadPncpShardForUf,
  loadSisserResumo,
  loadVtnReferencia,
  loadZarcShardForUf,
  searchMunicipiosInMemory,
} from "./catalogs.js";
import { calcularCreditoSafra } from "./credito-safra.js";
import { gerarCalendarioCampo } from "./calendario-campo.js";
import { analisarContratoAgrario } from "./contratos-agrarios.js";
import { calcularFunrural } from "./funrural.js";
import { calcularIrpfLcdpr } from "./irpf-lcdpr.js";
import {
  AVISO_LEGAL_CAMPO,
  R_ZERO,
  fmtPctBr,
  formatDateBr,
  formatDecBr,
  rCmp,
  rFixed,
  rFormatBrl,
  rMul,
  rat,
  selectParamsVersion,
} from "./money.js";
import { enhancePanelWithReactiveShell } from "./panel-enhancer.js";
import { bindCampoKeyboardShortcuts, closeCampoPopovers } from "./reactive-shell.js";
import {
  classifyUiError,
  createKpiElement,
  createResponsiveTable,
  humanizeErrorFields,
  humanizeSlug,
} from "./ui-formatters.js";
import { compararPfVsPjRural } from "./pf-vs-pj-rural.js";
import { detectRuralPiiInString } from "./pii.js";
import {
  listarProdutosPgpaf,
  listarProdutosPgpm,
  simularPgpmPgpaf,
} from "./pgpm-pgpaf.js";
import { simularPnaePaa } from "./pnae-paa.js";
import { AVISO_LEGAL_PECUARIA, calcularPecuaria } from "./pecuaria.js";
import {
  AREA_LABELS,
  AVISO_LEGAL_CAMPO_UTIL,
  MASSA_LABELS,
  UNIDADES_AREA,
  UNIDADES_MASSA,
  calcularCampoUtil,
} from "./campo-util.js";
import {
  AVISO_LEGAL_DELTA_T_CLIMA,
  calcularDeltaTClima,
  fetchOpenMeteoDeltaT72h,
} from "./delta-t-clima.js";
import {
  REGIAO_LABELS,
  REGIOES_TARIFARIAS,
  calcularEnergiaIrrigacao,
} from "./energia-irrigacao.js";
import { calcularRaioX } from "./raio-x.js";
import { calcularReformaRural } from "./reforma-rural.js";
import { avaliarRenegociacaoCredito } from "./renegociacao-credito.js";
import { conferirRomaneioGraos } from "./romaneio-graos.js";
import { avaliarSeguradoEspecial } from "./segurado-especial.js";
import { calcularTerraItr } from "./terra-itr.js";
import { calcularTrabalhoRural } from "./trabalho-rural.js";
import { registerCampoWebMcpTools } from "./webmcp.js";
import {
  AVISO_ANALISE_SOLO,
  CALENDARIO_DECENDIOS,
  GUIA_SOLOS_AD,
  consultarZarcOffline,
  gerarDeeplinkAtlasRisco,
  listarCulturasDoShard,
} from "./zarc.js";

const VALID_TABS = [
  "raio-x",
  "zarc",
  "funrural",
  "reforma-rural",
  "credito-safra",
  "garantia-safra",
  "terra-itr",
  "irpf-lcdpr",
  "calendario-campo",
  "segurado-especial",
  "trabalho-rural",
  "compras-publicas",
  "pgpm-pgpaf",
  "contratos-agrarios",
  "pf-vs-pj-rural",
  "renegociacao-credito",
  "romaneio-graos",
  "pecuaria",
  "boi-gordo",
  "pecuaria-leite",
  "campo-util",
  "calagem",
  "semeadura",
  "calibracao-pulverizador",
  "medidas-agrarias",
  "energia-irrigacao",
  "delta-t-clima",
];
const TAB_LABELS = {
  "raio-x": "Raio-X 60s",
  zarc: "ZARC 2026/27",
  funrural: "FUNRURAL 2027",
  "reforma-rural": "Reforma Rural",
  "credito-safra": "Crédito Safra",
  "garantia-safra": "Garantia-Safra",
  "terra-itr": "Terra & ITR",
  "irpf-lcdpr": "IRPF & LCDPR",
  "calendario-campo": "Calendário Rural",
  "segurado-especial": "Segurado Especial",
  "trabalho-rural": "Trabalho Rural",
  "compras-publicas": "PNAE & PAA",
  "pgpm-pgpaf": "PGPM & PGPAF",
  "contratos-agrarios": "Contratos Agrários",
  "pf-vs-pj-rural": "PF vs. PJ Rural",
  "renegociacao-credito": "Renegociação Rural",
  "romaneio-graos": "Romaneio de Grãos",
  pecuaria: "Pecuária & Lotação ITR",
  "boi-gordo": "Boi Gordo",
  "pecuaria-leite": "Pecuária Leiteira",
  "campo-util": "Canivete Agronômico",
  calagem: "Calagem de Solo",
  semeadura: "Taxa de Semeadura",
  "calibracao-pulverizador": "Calibração de Pulverizador",
  "medidas-agrarias": "Medidas Agrárias",
  "energia-irrigacao": "Energia & Irrigação",
  "delta-t-clima": "Janela Delta-T 72h",
};
const MESES_SIGLA = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];

const DIRECT_SPLIT_PANELS = new Set([
  "garantia-safra",
  "calagem",
  "semeadura",
  "calibracao-pulverizador",
  "medidas-agrarias",
  "boi-gordo",
  "pecuaria-leite",
]);

const SPLIT_FALLBACK_PANELS = {};

const appState = {
  params: null,
  munis: null,
  activeTab: "hub",
  activeMode: "",
  track: "auto",
  selectedMuni: null,
  version: "2027-01",
  pendingShareState: null,
  keyboardShortcutsCleanup: null,
  sessionStore: createCampoSessionStore(),
  hubFilters: {
    query: "",
    category: "",
    triageId: "",
  },
};

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "className") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on") && typeof v === "function") {
      node.addEventListener(k.slice(2).toLowerCase(), v);
    } else if (v === true) {
      node.setAttribute(k, "");
    } else {
      node.setAttribute(k, String(v));
    }
  }
  for (const child of Array.isArray(children) ? children : [children]) {
    if (child === null || child === undefined || child === false) continue;
    node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function showPiiError(container, message) {
  clear(container);
  container.appendChild(
    el("div", { className: "pii-error-banner", role: "alert" }, [
      el("strong", { text: "Entrada bloqueada por privacidade: " }),
      message,
    ]),
  );
}

function showFormError(container, err) {
  const classified = classifyUiError(err);
  if (classified.kind === "pii") {
    showPiiError(container, classified.message);
    return;
  }
  clear(container);
  container.appendChild(
    el("div", { className: "alert-box is-warn", role: "alert" }, [
      el("strong", { text: classified.prefix }),
      classified.message,
    ]),
  );
}

function guardFormTextInputs(form) {
  const inputs = form.querySelectorAll("input[type='text'], input[type='search'], textarea");
  for (const inp of inputs) {
    if (inp.dataset.skipPiiCheck === "1") continue;
    const hit = detectRuralPiiInString(inp.value);
    if (hit) {
      return `O campo "${inp.labels?.[0]?.textContent?.trim() || inp.name}" contém dado não permitido: ${hit}`;
    }
  }
  return null;
}

function makeKpi(label, value, sub = "", highlight = false) {
  return createKpiElement(document, label, value, sub, highlight);
}

function wrapReactivePanel({
  slug,
  title,
  resultTitle,
  badgeText,
  badgeClass,
  category = "",
  subtitle = "",
  enableShareCard = undefined,
  form,
  resultBox,
  mode = "hybrid",
  debounceMs = 300,
  runImmediately = true,
  sessionBindings = null,
  getCustomShareUrl = null,
  legalNotice = AVISO_LEGAL_CAMPO,
  onTriggerCompute,
  onAfterHydrate = null,
}) {
  const toolMeta = HUB_TOOLS.find((t) => t.slug === slug);
  const catMeta = toolMeta ? HUB_CATEGORIES.find((c) => c.id === toolMeta.category) : null;
  const resolvedCategory = category || catMeta?.title || "Simulador Rural Offline";
  return enhancePanelWithReactiveShell({
    doc: document,
    slug,
    title,
    resultTitle,
    badgeText,
    badgeClass,
    category: resolvedCategory,
    subtitle,
    enableShareCard,
    form,
    resultBox,
    mode,
    debounceMs,
    runImmediately,
    sessionStore: appState.sessionStore,
    sessionBindings,
    pendingShareState: appState.pendingShareState,
    clearPendingShareState: () => {
      appState.pendingShareState = null;
    },
    baseShareUrl: VALID_TABS.includes(slug)
      ? new URL(`${slug}/`, APP_ROOT_URL).href
      : APP_ROOT_URL.href,
    getCustomShareUrl,
    competencia: `Base ${appState.version}`,
    legalNotice,
    onTriggerCompute,
    onAfterHydrate,
  });
}

function makeAlertsList(alertas) {
  if (!Array.isArray(alertas) || alertas.length === 0) return null;
  const wrap = el("div", { className: "mt-sm" });
  for (const a of alertas) {
    if (typeof a === "string") {
      wrap.appendChild(el("div", { className: "alert-box is-info", text: humanizeErrorFields(a) }));
    } else {
      const sev = a.severidade || "info";
      const box = el("div", { className: `alert-box is-${sev}` }, [
        el("strong", {
          text: `${humanizeErrorFields(a.titulo)}${a.provisional ? " [Provisório]" : ""}${a.data_limite ? ` — até ${formatDateBr(a.data_limite)}` : ""}`,
        }),
        el("div", { text: humanizeErrorFields(a.detalhe) }),
      ]);
      if (a.deeplink && VALID_TABS.includes(a.modulo)) {
        box.appendChild(
          el("div", { className: "mt-sm" }, [
            el(
              "button",
              {
                type: "button",
                className: "icon-btn",
                onClick: () => {
                  const hashIdx = a.deeplink.indexOf("#s=");
                  if (hashIdx !== -1) applyHashState(a.deeplink.slice(hashIdx), a.modulo);
                  switchTab(a.modulo);
                },
              },
              `Abrir em ${TAB_LABELS[a.modulo] || a.modulo}`,
            ),
          ]),
        );
      }
      wrap.appendChild(box);
    }
  }
  return wrap;
}

function makeCitationsBlock(citacoes) {
  if (!Array.isArray(citacoes) || citacoes.length === 0) return null;
  const ul = el("ul");
  for (const c of citacoes) {
    const li = el("li");
    li.appendChild(el("strong", { text: `${c.norma} (${c.dispositivo})` }));
    if (c.provisional) {
      li.appendChild(el("span", { className: "badge badge-warn", text: " Provisório" }));
    }
    if (c.resumo) li.appendChild(document.createTextNode(` — ${c.resumo} `));
    if (c.url_oficial) {
      li.appendChild(
        el("a", { href: c.url_oficial, rel: "noopener noreferrer", target: "_blank", text: "Fonte oficial" }),
      );
    }
    ul.appendChild(li);
  }
  return el("details", { className: "details-block" }, [
    el("summary", { text: `Base legal e citações (${citacoes.length})` }),
    ul,
  ]);
}

function makeShareBox(shareHash) {
  const fullUrl = `${window.location.origin}${window.location.pathname}${shareHash}`;
  const qrContainer = el("div", { className: "share-qr", "aria-label": "QR Code offline do link" });
  try {
    const svg = createQrSvgElement(document, fullUrl, {
      size: 100,
      label: "QR Code offline do link",
    });
    if (svg) qrContainer.appendChild(svg);
  } catch {
    qrContainer.textContent = "QR indisponível";
  }
  const copyMsg = el("span", { className: "small-muted mt-sm", role: "status" });
  const copyBtn = el(
    "button",
    {
      type: "button",
      className: "btn-secondary",
      onClick: async () => {
        try {
          await navigator.clipboard.writeText(fullUrl);
          copyMsg.textContent = " Link copiado com sucesso!";
        } catch {
          copyMsg.textContent = ` Link: ${fullUrl}`;
        }
      },
    },
    "Copiar link seguro (#s=)",
  );
  const printBtn = el(
    "button",
    { type: "button", className: "btn-secondary", onClick: () => window.print() },
    "Imprimir dossiê A4",
  );
  return el("div", { className: "share-box" }, [
    qrContainer,
    el("div", { className: "share-info" }, [
      el("strong", { text: "Compartilhe sem expor dados pessoais" }),
      el("p", {
        text: "O link abaixo guarda apenas município IBGE e parâmetros anônimos no fragmento #s= (nunca enviado ao servidor).",
      }),
      el("div", { className: "actions-row" }, [copyBtn, printBtn]),
      copyMsg,
    ]),
  ]);
}

function makeMuniPicker(idPrefix, initialMuni, onSelect) {
  const hiddenInput = el("input", {
    type: "hidden",
    name: "code_muni",
    id: `${idPrefix}-code-muni`,
    value: initialMuni ? String(initialMuni.code_muni) : "",
  });
  const listId = `${idPrefix}-muni-suggestions`;
  const searchInput = el("input", {
    type: "text",
    id: `${idPrefix}-muni-search`,
    role: "combobox",
    "aria-autocomplete": "list",
    "aria-expanded": "false",
    "aria-controls": listId,
    "data-reactive-ignore": "1",
    placeholder: "Digite o município ou IBGE (ex.: Sorriso)",
    autocomplete: "off",
    value: initialMuni ? `${initialMuni.name}/${initialMuni.uf} (${initialMuni.code_muni})` : "",
  });
  const list = el("ul", { id: listId, className: "muni-suggestions is-hidden", role: "listbox" });
  const setExpanded = (expanded) => {
    list.classList.toggle("is-hidden", !expanded);
    searchInput.setAttribute("aria-expanded", expanded ? "true" : "false");
  };
  const metaHint = el("span", {
    className: "field-hint",
    text: initialMuni
      ? `MF: ${initialMuni.mf_ha} ha · Bioma: ${initialMuni.bioma}${initialMuni.sudene ? " · SUDENE" : ""}`
      : "Base offline: 5.573 municípios IBGE",
  });

  function updateSuggestions() {
    const val = searchInput.value;
    const piiHit = detectRuralPiiInString(val);
    if (piiHit) {
      metaHint.textContent = piiHit;
      setExpanded(false);
      return;
    }
    if (!appState.munis) return;
    const matches = searchMunicipiosInMemory(appState.munis.all, val, 10);
    clear(list);
    if (matches.length === 0) {
      setExpanded(false);
      return;
    }
    for (const m of matches) {
      const btn = el(
        "button",
        {
          type: "button",
          onClick: () => {
            hiddenInput.value = String(m.code_muni);
            searchInput.value = `${m.name}/${m.uf} (${m.code_muni})`;
            metaHint.textContent = `MF: ${m.mf_ha} ha · Bioma: ${m.bioma}${m.sudene ? " · SUDENE" : ""}`;
            setExpanded(false);
            appState.selectedMuni = m;
            if (appState.sessionStore && m?.code_muni) {
              appState.sessionStore.setMany({
                municipio_ibge: String(m.code_muni),
                uf: String(m.uf || ""),
              });
            }
            if (onSelect) onSelect(m);
          },
        },
        `${m.name}/${m.uf} — IBGE ${m.code_muni} (MF ${m.mf_ha} ha)`,
      );
      list.appendChild(el("li", { role: "option" }, btn));
    }
    setExpanded(true);
  }

  searchInput.addEventListener("input", updateSuggestions);
  searchInput.addEventListener("focus", () => {
    if (searchInput.dataset.suppressFocusOpen === "1") {
      delete searchInput.dataset.suppressFocusOpen;
      return;
    }
    updateSuggestions();
  });
  searchInput.addEventListener("blur", () => {
    setTimeout(() => setExpanded(false), 180);
  });

  return el("div", { className: "field muni-picker" }, [
    el("label", { for: `${idPrefix}-muni-search`, text: "Município (IBGE)" }),
    searchInput,
    hiddenInput,
    list,
    metaHint,
  ]);
}

function getSelectedMuniFromForm(form) {
  const codeStr = form.querySelector("input[name='code_muni']")?.value;
  if (!codeStr || !appState.munis) return appState.selectedMuni;
  return appState.munis.byCode.get(Number(codeStr)) || appState.selectedMuni;
}

function renderDecendioGrid(decendios) {
  const grid = el("div", { className: "dec-grid" });
  for (let m = 0; m < 12; m += 1) {
    const cells = el("div", { className: "dec-cells" });
    for (let d = 0; d < 3; d += 1) {
      const idx = m * 3 + d;
      const risk = decendios[idx] || 0;
      const title = `${CALENDARIO_DECENDIOS[idx].rotulo}: ${risk ? `${risk}% de risco` : "não indicado"}`;
      cells.appendChild(
        el("div", {
          className: risk ? `dec-cell r-${risk}` : "dec-cell",
          title,
          text: risk ? String(risk) : "·",
        }),
      );
    }
    grid.appendChild(
      el("div", { className: "dec-month" }, [el("span", { text: MESES_SIGLA[m] }), cells]),
    );
  }
  return grid;
}

function renderZarcResultInto(container, res, muni) {
  clear(container);
  const hist = res.historico_climatico;
  container.appendChild(
    el("div", { className: "kpi-grid" }, [
      makeKpi("Status ZARC", res.status === "ok" ? `${res.janelas.length} janela(s)` : res.status === "shard_indisponivel" ? "UF não baixada" : "Sem registros", `${muni.name}/${muni.uf}`, res.status === "ok"),
      makeKpi("Decretos S2iD (seca)", String(hist.s2id_seca_count), hist.s2id_seca_ultimo_ano ? `Último: ${hist.s2id_seca_ultimo_ano}` : "Sem registro"),
      makeKpi("Excesso hídrico", String(hist.s2id_excesso_hidrico_count), "S2iD/DOU histórico"),
      makeKpi("AdaptaBrasil Seca", hist.adapta_drought_class || "n/d", hist.adapta_drought_2030_pess ? `2030: ${fmtPctBr(hist.adapta_drought_2030_pess)}` : ""),
    ]),
  );

  // Links de contexto climático (sempre explícitos e iniciados pelo usuário)
  const climaStatus = el("span", { className: "small-muted" });
  const meteoBtn = el(
    "button",
    {
      type: "button",
      className: "btn-secondary",
      onClick: async () => {
        climaStatus.textContent = " Consultando Open-Meteo (centróide IBGE)...";
        try {
          const out = await fetchOpenMeteoCentroid72h(muni);
          climaStatus.textContent = ` Chuva 72h no centróide IBGE: ${out.chuva_72h_mm} mm (${out.horas_analisadas}h).`;
        } catch (err) {
          climaStatus.textContent = ` Indisponível offline: ${err.message}`;
        }
      },
    },
    "Consultar chuva 72h (online opcional)",
  );
  container.appendChild(
    el("div", { className: "actions-row" }, [
      meteoBtn,
      el("a", { className: "btn-secondary", href: gerarDeeplinkAtlasRisco(muni.code_muni) }, "Abrir no Atlas de Risco BR"),
      climaStatus,
    ]),
  );

  const alertsEl = makeAlertsList(res.alertas);
  if (alertsEl) container.appendChild(alertsEl);

  const showMax = 20;
  for (const j of res.janelas.slice(0, showMax)) {
    container.appendChild(
      el("div", { className: "zarc-card" }, [
        el("div", { className: "zarc-meta" }, [
          el("strong", { text: `${j.cultura} (${j.safra})` }),
          el("span", { text: `Solo: ${j.solo_label}` }),
          el("span", { text: `Ciclo: ${j.ciclo}` }),
          el("span", { text: `Manejo: ${j.manejo_label}` }),
          el("span", { text: `Portaria: ${j.portaria}` }),
          j.melhor_risco_pct ? el("span", { className: "badge", text: `Melhor risco: ${j.melhor_risco_pct}%` }) : null,
          j.safra_fallback ? el("span", { className: "badge badge-warn", text: "Fallback 2025/26" }) : null,
        ]),
        renderDecendioGrid(j.decendios),
      ]),
    );
  }
  if (res.janelas.length > showMax) {
    container.appendChild(
      el("p", {
        className: "small-muted mt-sm",
        text: `Exibindo as primeiras ${showMax} de ${res.janelas.length} janelas. Refine os filtros de cultura, solo ou safra.`,
      }),
    );
  }

  // Guia educativo AD1-AD6
  const soilRows = GUIA_SOLOS_AD.map((s) =>
    el("tr", {}, [
      el("td", { text: s.classe }),
      el("td", { text: s.faixa_ad_descricao }),
      el("td", { text: s.perfil_textural_educativo }),
    ]),
  );
  container.appendChild(
    el("details", { className: "details-block" }, [
      el("summary", { text: "Guia educativo de solos AD1–AD6 (IN SPA/MAPA nº 1/2022)" }),
      el("p", { className: "small-muted mt-sm", text: AVISO_ANALISE_SOLO }),
      el("div", { className: "table-wrap" }, [
        el("table", {}, [
          el("thead", {}, el("tr", {}, [el("th", { text: "Classe" }), el("th", { text: "Água disponível" }), el("th", { text: "Perfil textual" })])),
          el("tbody", {}, soilRows),
        ]),
      ]),
    ]),
  );

  const citEl = makeCitationsBlock(res.citacoes);
  if (citEl) container.appendChild(citEl);
}

function buildPanelRaioX() {
  let lastShareHash = "";
  let reactiveCtrl = null;
  const resultBox = el("div", { className: "result-area", id: "result-raio-x" });
  const form = el("form", { className: "panel" });
  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Raio-X do Produtor Rural em 60s" }),
        el("p", { text: "Diagnóstico integrado e anônimo: módulos fiscais, FUNRURAL 2027, Reforma (LC 214), Plano Safra e risco climático." }),
      ]),
      el("span", { className: "badge", text: "Sem cadastro · 100% no aparelho" }),
    ]),
  );

  const grid = el("div", { className: "form-grid" }, [
    makeMuniPicker("rx", appState.selectedMuni, () => {
      if (reactiveCtrl) reactiveCtrl.trigger();
    }),
    el("div", { className: "field" }, [
      el("label", { for: "rx-area", text: "Área total (ha)" }),
      el("input", { id: "rx-area", name: "area_total_ha", type: "text", value: "50" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-receita", text: "Receita bruta anual (R$)" }),
      el("input", { id: "rx-receita", name: "receita_bruta_anual_brl", type: "text", value: "250000" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-folha", text: "Folha salarial anual (R$, opcional)" }),
      el("input", { id: "rx-folha", name: "folha_salarial_anual_brl", type: "text", value: "0" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-perfil", text: "Perfil do produtor" }),
      el("select", { id: "rx-perfil", name: "perfil_produtor" }, [
        el("option", { value: "pf_familiar_caf", text: "Agricultor familiar com CAF/DAP" }),
        el("option", { value: "pf_produtor", text: "Produtor rural PF (contribuinte individual)", selected: true }),
        el("option", { value: "pj_rural", text: "Pessoa Jurídica rural" }),
      ]),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-pct-rural", text: "% renda agropecuária" }),
      el("input", { id: "rx-pct-rural", name: "percentual_renda_agropecuaria_pct", type: "text", value: "100" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-cultura", text: "Cultura principal (opcional)" }),
      el("input", { id: "rx-cultura", name: "cultura_principal", type: "text", placeholder: "Ex.: Soja, Milho, Feijão" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-solo", text: "Solo AD1–AD6 (opcional)" }),
      el("select", { id: "rx-solo", name: "solo" }, [
        el("option", { value: "", text: "Todos os solos" }),
        ...GUIA_SOLOS_AD.map((s) => el("option", { value: s.classe, text: `${s.classe} (${s.faixa_ad_descricao})` })),
      ]),
    ]),
  ]);
  form.appendChild(grid);

  const v2Grid = el("div", { className: "form-grid mt-sm" }, [
    el("div", { className: "field" }, [
      el("label", { for: "rx-parceria-flag", text: "Possui contrato de parceria rural?" }),
      el("select", { id: "rx-parceria-flag", name: "tem_contrato_parceria" }, [
        el("option", { value: "0", text: "Não informar" }),
        el("option", { value: "1", text: "Sim, avaliar teto e risco" }),
      ]),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-cota-parceria", text: "Cota-parte na parceria (%, opcional)" }),
      el("input", { id: "rx-cota-parceria", name: "cota_parte_parceria_pct", type: "text", placeholder: "Ex.: 25" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-modalidade-parceria", text: "Modalidade da parceria" }),
      el("select", { id: "rx-modalidade-parceria", name: "modalidade_parceria" }, [
        el("option", { value: "terra_nua", text: "Terra nua (teto 20%)" }),
        el("option", { value: "terra_preparada", text: "Terra preparada (teto 25%)" }),
        el("option", { value: "terra_preparada_moradia", text: "Preparada + moradia (teto 30%)" }),
        el("option", { value: "conjunto_benfeitorias", text: "Conjunto benfeitorias (teto 40%)" }),
        el("option", { value: "maquinas_insumos_cria", text: "Máquinas/insumos/cria (teto 50%)" }),
        el("option", { value: "pecuaria_ultra_extensiva", text: "Pecuária ultra-extensiva (teto 75%)" }),
      ]),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-despesas-ded", text: "Despesas dedutíveis anuais (R$, PF/PJ)" }),
      el("input", { id: "rx-despesas-ded", name: "despesas_dedutiveis_anual_brl", type: "text", placeholder: "Ex.: 650000" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-incluir-pfpj", text: "Forçar comparativo PF vs. PJ Rural?" }),
      el("select", { id: "rx-incluir-pfpj", name: "incluir_pf_vs_pj" }, [
        el("option", { value: "0", text: "Somente se informar despesas ou RBA ≥ R$ 1M" }),
        el("option", { value: "1", text: "Sim, calcular agora" }),
      ]),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-saldo-divida", text: "Saldo devedor rural (R$, MCR 2-6-4)" }),
      el("input", { id: "rx-saldo-divida", name: "saldo_devedor_rural_brl", type: "text", placeholder: "Ex.: 180000" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-taxa-divida", text: "Taxa anual contratada (%, opcional)" }),
      el("input", { id: "rx-taxa-divida", name: "taxa_contratual_anual_pct", type: "text", placeholder: "Ex.: 8.0" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-area-pastagem", text: "Área de pastagem (ha, pecuária/ITR)" }),
      el("input", { id: "rx-area-pastagem", name: "area_pastagem_ha", type: "text", placeholder: "Ex.: 120" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-cabecas-eq", text: "Bovinos equivalentes (nº cabeças)" }),
      el("input", { id: "rx-cabecas-eq", name: "cabecas_bovinas_equivalentes", type: "text", placeholder: "Ex.: 80" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-irr-cv", text: "Potência irrigação (cv, opcional)" }),
      el("input", { id: "rx-irr-cv", name: "potencia_irrigacao_cv", type: "text", placeholder: "Ex.: 30" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "rx-irr-horas", text: "Horas de irrigação/dia (opcional)" }),
      el("input", { id: "rx-irr-horas", name: "horas_irrigacao_dia", type: "text", placeholder: "Ex.: 10" }),
    ]),
  ]);

  form.appendChild(
    el("details", { className: "mt-md" }, [
      el("summary", {
        text: "Aprofundar diagnóstico (opcional): contratos, PF/PJ, dívida, pecuária e irrigação",
      }),
      el("p", {
        className: "small-muted mt-sm",
        text: "Todos os campos abaixo são opcionais e permanecem 100% no seu aparelho (sem nomes, CPF, CAR, brinco ou código da conta de luz).",
      }),
      v2Grid,
    ]),
  );

  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Gerar Raio-X completo" }),
    ]),
  );

  const runCompute = async () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const muni = getSelectedMuniFromForm(form);
    if (!muni) return showFormError(resultBox, new Error("Selecione um município IBGE válido na lista."));

    const fd = new FormData(form);
    const optStr = (name) => {
      const v = String(fd.get(name) || "").trim();
      return v || null;
    };
    const cultura = optStr("cultura_principal");
    let shard = null;
    if (cultura) {
      try {
        shard = await loadZarcShardForUf(muni.uf);
      } catch {
        shard = null;
      }
    }
    try {
      const res = calcularRaioX(
        {
          code_muni: muni.code_muni,
          area_total_ha: String(fd.get("area_total_ha") || "0"),
          receita_bruta_anual_brl: String(fd.get("receita_bruta_anual_brl") || "0"),
          folha_salarial_anual_brl: String(fd.get("folha_salarial_anual_brl") || "0"),
          perfil_produtor: String(fd.get("perfil_produtor") || "pf_produtor"),
          percentual_renda_agropecuaria_pct: String(fd.get("percentual_renda_agropecuaria_pct") || "100"),
          cultura_principal: cultura,
          solo: optStr("solo"),
          modo_visao: appState.track,
          tem_contrato_parceria: String(fd.get("tem_contrato_parceria") || "0") === "1",
          cota_parte_parceria_pct: optStr("cota_parte_parceria_pct"),
          modalidade_parceria: String(fd.get("modalidade_parceria") || "terra_nua"),
          incluir_pf_vs_pj: String(fd.get("incluir_pf_vs_pj") || "0") === "1",
          despesas_dedutiveis_anual_brl: optStr("despesas_dedutiveis_anual_brl"),
          saldo_devedor_rural_brl: optStr("saldo_devedor_rural_brl"),
          taxa_contratual_anual_pct: optStr("taxa_contratual_anual_pct"),
          area_pastagem_ha: optStr("area_pastagem_ha"),
          cabecas_bovinas_equivalentes: optStr("cabecas_bovinas_equivalentes"),
          potencia_irrigacao_cv: optStr("potencia_irrigacao_cv"),
          horas_irrigacao_dia: optStr("horas_irrigacao_dia"),
        },
        muni,
        appState.params,
        shard,
        { versionOrDate: appState.version },
      );

      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Trilha recomendada", humanizeSlug("track", res.trilha_recomendada), res.trilha_motivo, true),
          makeKpi("Módulos fiscais", `${fmtPctBr(res.terra_itr.modulos_fiscais)} MF`, `Porte: ${humanizeSlug("porte", res.terra_itr.porte_fundiario)}`),
          makeKpi("FUNRURAL mais econômico", humanizeSlug("funrural", res.funrural.opcao_mais_economica), `Economia: ${rFormatBrl(res.funrural.economia_anual_brl)}/ano`),
          makeKpi("Reforma LC 214/2025", humanizeSlug("reforma_status", res.reforma_rural.enquadramento), `Corte: ${rFormatBrl(res.reforma_rural.limite_nao_contribuinte_brl)}`),
          makeKpi("Plano Safra 26/27", res.credito_safra.enquadramento_plano_safra.toUpperCase(), res.credito_safra.simulacao.linha_nome),
          makeKpi("Histórico seca S2iD", `${res.historico_climatico.s2id_seca_count} decreto(s)`, `${muni.name}/${muni.uf}`),
        ]),
      );
      if (Array.isArray(res.modulos_complementares_v2) && res.modulos_complementares_v2.length) {
        resultBox.appendChild(
          el("h3", { className: "section-subtitle", text: "Oportunidades e alertas complementares (Raio-X v2)" }),
        );
        const v2List = el(
          "div",
          { className: "kpi-grid" },
          res.modulos_complementares_v2.map((op) =>
            el("div", { className: "kpi-card" }, [
              el("div", { className: "kpi-label", text: humanizeSlug("module", op.modulo) }),
              el("div", { className: "kpi-value", text: op.titulo }),
              el("p", { className: "small-muted", text: op.resumo }),
              VALID_TABS.includes(op.modulo)
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "icon-btn",
                      onClick: () => switchTab(op.modulo),
                    },
                    `Abrir em ${TAB_LABELS[op.modulo] || op.modulo} →`,
                  )
                : el("span", {
                    className: "small-muted",
                    text: `Módulo: ${op.modulo}`,
                  }),
            ]),
          ),
        );
        resultBox.appendChild(v2List);
      }
      resultBox.appendChild(el("h3", { className: "section-subtitle", text: "Alertas priorizados por prazo e severidade" }));
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      lastShareHash = res.share_hash || "";
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "raio-x",
    title: "Raio-X do Produtor em 60s",
    subtitle: "Diagnóstico integrado de porte, FUNRURAL, Reforma 2027 e Plano Safra",
    enableShareCard: true,
    resultTitle: "Diagnóstico em tempo real",
    badgeText: "Atualiza ao digitar",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "area_total_ha",
      receita_bruta_anual: "receita_bruta_anual_brl",
      folha_salarial_anual: "folha_salarial_anual_brl",
      cultura_principal: "cultura_principal",
    },
    getCustomShareUrl: () =>
      lastShareHash ? `${new URL("raio-x/", APP_ROOT_URL).href}${lastShareHash}` : null,
    onTriggerCompute: () => {
      void runCompute();
    },
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelZarc() {
  const resultBox = el("div", { className: "result-area", id: "result-zarc" });
  const ufStatus = el("span", { className: "small-muted" });
  const culturaList = el("datalist", { id: "zarc-culturas-list" });
  let activeShard = null;
  let reactiveCtrl = null;

  async function refreshUfBadge(muni) {
    if (!muni) return;
    const cached = await isZarcUfCached(muni.uf);
    ufStatus.textContent = cached
      ? `Base ZARC de ${muni.uf} pronta offline no aparelho.`
      : `Base ZARC de ${muni.uf} baixada sob demanda com verificação digital.`;
  }

  const form = el("form", { className: "panel" });
  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "ZARC 2026/2027 & Risco Climático" }),
        el("p", { text: "Janelas de 36 decêndios (20%/30%/40%), solos AD1–AD6, S2iD/DOU e AdaptaBrasil." }),
      ]),
      ufStatus,
    ]),
  );

  const grid = el("div", { className: "form-grid" }, [
    makeMuniPicker("zarc", appState.selectedMuni, (m) => {
      activeShard = null;
      refreshUfBadge(m);
      if (reactiveCtrl) reactiveCtrl.trigger();
    }),
    el("div", { className: "field" }, [
      el("label", { for: "zarc-cultura", text: "Cultura" }),
      el("input", { id: "zarc-cultura", name: "cultura", type: "text", list: "zarc-culturas-list", value: "Soja" }),
      culturaList,
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "zarc-solo", text: "Solo (AD1–AD6 ou Tipo 1–3)" }),
      el("select", { id: "zarc-solo", name: "solo" }, [
        el("option", { value: "", text: "Todos os solos" }),
        ...GUIA_SOLOS_AD.map((s) => el("option", { value: s.classe, text: `${s.classe} (${s.faixa_ad_descricao})` })),
        el("option", { value: "1", text: "Legado Tipo 1" }),
        el("option", { value: "2", text: "Legado Tipo 2" }),
        el("option", { value: "3", text: "Legado Tipo 3" }),
      ]),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "zarc-safra", text: "Safra (opcional)" }),
      el("select", { id: "zarc-safra", name: "safra" }, [
        el("option", { value: "", text: "Todas (2026/27 + Perenes)" }),
        el("option", { value: "2026/2027", text: "2026/2027" }),
        el("option", { value: "PERENE", text: "Perene" }),
        el("option", { value: "OLERICOLA", text: "Olerícola" }),
        el("option", { value: "SEM_SAFRA", text: "Sem safra" }),
      ]),
    ]),
  ]);
  form.appendChild(grid);
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Consultar ZARC offline" }),
    ]),
  );

  const runCompute = async () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const muni = getSelectedMuniFromForm(form);
    if (!muni) return showFormError(resultBox, new Error("Selecione um município IBGE válido."));

    clear(resultBox);
    resultBox.appendChild(el("p", { className: "small-muted", text: `Carregando base offline do ZARC de ${muni.uf}...` }));
    try {
      activeShard = await loadZarcShardForUf(muni.uf);
      refreshUfBadge(muni);
      clear(culturaList);
      for (const cult of listarCulturasDoShard(activeShard, muni.code_muni)) {
        culturaList.appendChild(el("option", { value: cult }));
      }
      const fd = new FormData(form);
      const res = consultarZarcOffline(muni, activeShard, {
        cultura: String(fd.get("cultura") || "").trim() || null,
        solo: String(fd.get("solo") || "").trim() || null,
        safra: String(fd.get("safra") || "").trim() || null,
      });
      renderZarcResultInto(resultBox, res, muni);
      const cultivaresBox = el("div", { className: "details-block mt-sm" });
      resultBox.appendChild(cultivaresBox);
      const cultQuery = String(fd.get("cultura") || "")
        .trim()
        .replace(/\s+/g, " ")
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .toLowerCase();
      void loadCultivaresResumo()
        .then(({ manifest, data }) => {
          clear(cultivaresBox);
          if (manifest.status !== "ok") {
            cultivaresBox.appendChild(
              el("p", {
                className: "small-muted",
                text: `Índice de cultivares SISZARC (${manifest.fonte}): aguardando coleta de relatório limpo por cultura/UF.`,
              }),
            );
            return;
          }
          const ufMap = data[muni.uf] || {};
          const matches = [];
          for (const [k, rows] of Object.entries(ufMap)) {
            if (!cultQuery || k.includes(cultQuery)) {
              if (Array.isArray(rows)) matches.push(...rows);
            }
          }
          if (matches.length === 0) {
            cultivaresBox.remove();
            return;
          }
          cultivaresBox.appendChild(
            el("p", {
              className: "small-muted",
              text: `Cultivares SISZARC (${manifest.fonte}): ${matches.length} registro(s) para ${muni.uf}.`,
            }),
          );
          cultivaresBox.appendChild(
            el(
              "ul",
              {},
              matches.slice(0, 8).map((item) =>
                el("li", {
                  text: `${item.cultivar}${item.grupo_ciclo ? ` · ${item.grupo_ciclo}` : ""}${item.obtentor_mantenedor ? ` · ${item.obtentor_mantenedor}` : ""}`,
                }),
              ),
            ),
          );
          if (matches.length > 8) {
            cultivaresBox.appendChild(
              el("p", {
                className: "small-muted",
                text: `(e mais ${matches.length - 8} registro(s))`,
              }),
            );
          }
        })
        .catch(() => {
          cultivaresBox.remove();
        });
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  if (appState.selectedMuni) refreshUfBadge(appState.selectedMuni);
  const enhanced = wrapReactivePanel({
    slug: "zarc",
    title: "ZARC 2026/27 & Risco Climático",
    resultTitle: "Janelas de plantio (36 decêndios)",
    badgeText: "Base por UF offline",
    form,
    resultBox,
    sessionBindings: {
      cultura_principal: "cultura",
    },
    onTriggerCompute: () => {
      void runCompute();
    },
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelFunrural() {
  const resultBox = el("div", { className: "result-area", id: "result-funrural" });
  const form = el("form", { className: "panel" });
  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "FUNRURAL 2027 — Comercialização × Folha" }),
        el("p", { text: "Ano híbrido 2027 (jan–fev LC 224 vs. mar–dez LC 239 prov.), SENAR mantido e prazo irretratável." }),
      ]),
      el("span", { className: "badge badge-warn", text: "Prazo: 19/02/2027" }),
    ]),
  );

  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "fun-perfil", text: "Perfil previdenciário" }),
        el("select", { id: "fun-perfil", name: "perfil" }, [
          el("option", { value: "pf_contribuinte_individual", text: "PF Contribuinte Individual (empregador)" }),
          el("option", { value: "pj_rural", text: "Pessoa Jurídica Rural" }),
          el("option", { value: "segurado_especial", text: "Segurado Especial (1,50% fixo)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "fun-ano", text: "Ano-calendário" }),
        el("select", { id: "fun-ano", name: "ano_referencia" }, [
          el("option", { value: "2027", text: "2027 (ano híbrido)", selected: true }),
          el("option", { value: "2026", text: "2026 (LC 224)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "fun-receita", text: "Receita bruta anual (R$)" }),
        el("input", { id: "fun-receita", name: "receita_bruta_anual_brl", type: "text", value: "1000000" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "fun-folha", text: "Folha salarial anual (R$)" }),
        el("input", { id: "fun-folha", name: "folha_salarial_anual_brl", type: "text", value: "60000" }),
      ]),
      el("div", { className: "field", "data-show-when": "ano_referencia=2027" }, [
        el("label", { for: "fun-saz", text: "% receita jan–fev (sazonalidade 2027, opcional)" }),
        el("input", { id: "fun-saz", name: "percentual_receita_jan_fev_pct", type: "text", placeholder: "Padrão linear 2/12" }),
      ]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Comparar regimes" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    try {
      const ano = Number(fd.get("ano_referencia") || 2027);
      const res = calcularFunrural(
        {
          perfil: String(fd.get("perfil")),
          ano_referencia: ano,
          receita_bruta_anual_brl: String(fd.get("receita_bruta_anual_brl") || "0"),
          folha_salarial_anual_brl: String(fd.get("folha_salarial_anual_brl") || "0"),
          percentual_receita_jan_fev_pct: String(fd.get("percentual_receita_jan_fev_pct") || "") || null,
        },
        appState.params,
        ano === 2027 ? "2027-01" : "2026-12",
      );
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Opção mais econômica", humanizeSlug("funrural", res.opcao_mais_economica), `Economia: ${rFormatBrl(res.economia_anual_brl)}/ano`, true),
          makeKpi("Total Comercialização", rFormatBrl(res.comercializacao_total_brl), `Alíquota efetiva: ${fmtPctBr(res.aliquota_efetiva_comercializacao_pct)}%`),
          makeKpi("Total Folha (+ SENAR)", res.folha_elegivel_opcao ? rFormatBrl(res.folha_total_brl) : "Não aplicável", res.folha_elegivel_opcao ? `SENAR mantido: ${rFormatBrl(res.folha_senar_sobre_comercializacao_brl)}` : "Somente comercialização"),
          makeKpi("Ponto de equilíbrio da folha", res.ponto_equilibrio_folha_brl ? rFormatBrl(res.ponto_equilibrio_folha_brl) : "n/a", res.ponto_equilibrio_folha_pct_receita ? `${fmtPctBr(res.ponto_equilibrio_folha_pct_receita)}% da receita` : ""),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "funrural",
    title: "FUNRURAL 2027 (Comercialização × Folha)",
    subtitle: "Comparativo comercialização × folha com SENAR mantido (LC nº 239/2026 prov., mar–dez/2027)",
    enableShareCard: true,
    resultTitle: "Comparativo ao vivo",
    badgeText: "Prazo 19/02/2027",
    badgeClass: "badge badge-warn",
    form,
    resultBox,
    sessionBindings: {
      receita_bruta_anual: "receita_bruta_anual_brl",
      folha_salarial_anual: "folha_salarial_anual_brl",
    },
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelReforma() {
  let reactiveCtrl = null;
  const resultBox = el("div", { className: "result-area", id: "result-reforma-rural" });
  const form = el("form", { className: "panel" });
  const activeParams = appState.params
    ? selectParamsVersion(appState.params, appState.version)
    : null;
  const rpGrupos = activeParams?.reforma_rural?.credito_presumido_grupos || [];
  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Reforma Tributária no Campo (LC nº 214/2025)" }),
        el("p", { text: "Verifique o corte de R$ 3,6 milhões/ano, dispensa de CNPJ técnico, crédito presumido do comprador e opção voluntária." }),
      ]),
      el("span", { className: "badge badge-warn", text: "Acordo STF provisório" }),
    ]),
  );

  const cInput = el("input", {
    id: "ref-c",
    name: "credito_presumido_c_pct",
    type: "text",
    placeholder: "Ex.: 2,615",
  });
  let presetSelect = null;
  const syncPresetFromInput = () => {
    if (!presetSelect) return;
    const raw = String(cInput.value || "").trim();
    if (!raw) {
      presetSelect.value = "";
      return;
    }
    const match = rpGrupos.find((g) => {
      try {
        return rCmp(rat(raw), rat(g.total_pct)) === 0;
      } catch {
        return false;
      }
    });
    presetSelect.value = match ? String(match.total_pct) : "";
  };
  cInput.addEventListener("input", syncPresetFromInput);

  const formFields = [
    el("div", { className: "field" }, [
      el("label", { for: "ref-tp", text: "Tipo de pessoa" }),
      el("select", { id: "ref-tp", name: "tipo_pessoa" }, [
        el("option", { value: "pf", text: "Pessoa Física rural" }),
        el("option", { value: "pj", text: "Pessoa Jurídica rural" }),
      ]),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "ref-receita", text: "Receita bruta anual (R$)" }),
      el("input", { id: "ref-receita", name: "receita_bruta_anual_brl", type: "text", value: "2500000" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "ref-b2b", text: "% vendas B2B / cooperativa" }),
      el("input", { id: "ref-b2b", name: "percentual_vendas_b2b_coop_pct", type: "text", value: "80" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "ref-insumos", text: "Insumos tributados/ano (R$)" }),
      el("input", { id: "ref-insumos", name: "insumos_tributados_anual_brl", type: "text", value: "500000" }),
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "ref-prod", text: "Regime do produto" }),
      el("select", { id: "ref-prod", name: "regime_produto" }, [
        el("option", { value: "redutor_60", text: "Redutor 60% (Anexo IX)" }),
        el("option", { value: "cesta_basica_zero", text: "Cesta básica (alíquota zero)" }),
        el("option", { value: "padrao", text: "Alíquota padrão cheia" }),
      ]),
    ]),
  ];
  if (Array.isArray(rpGrupos) && rpGrupos.length > 0) {
    const compactExample = (txt) => {
      const s = String(txt || "").trim();
      if (s.length <= 26) return s;
      const cut = s.slice(0, 26);
      const sp = cut.lastIndexOf(",");
      return `${(sp > 10 ? cut.slice(0, sp) : cut.trimEnd())}…`;
    };
    presetSelect = el(
      "select",
      {
        id: "ref-c-preset",
        "data-reactive-ignore": "1",
        onChange: (ev) => {
          const val = String(ev?.target?.value || "").trim();
          cInput.value = val ? val.replace(".", ",") : "";
          if (reactiveCtrl) reactiveCtrl.trigger();
        },
      },
      [
        el("option", { value: "", text: "Padrão 0,00% / manual" }),
        ...rpGrupos.map((g) => {
          const shortName = g.nome
            .replace(" (Portaria MF/CGIBS nº 17/2026)", "")
            .replace("Produtor rural integrado", "Integrado")
            .replace("Percentual geral", "Geral");
          return el("option", {
            value: String(g.total_pct),
            text: `${shortName} — ${fmtPctBr(g.total_pct)}% (${compactExample(g.exemplos)})`,
          });
        }),
      ],
    );
    formFields.push(
      el("div", { className: "field" }, [
        el("label", { for: "ref-c-preset", text: "Grupo oficial C (Portaria MF/CGIBS nº 17/2026)" }),
        presetSelect,
      ]),
    );
  }
  formFields.push(
    el("div", { className: "field" }, [
      el("label", { for: "ref-c", text: "Percentual C crédito presumido (%, opcional)" }),
      cInput,
    ]),
    el("div", { className: "field" }, [
      el("label", { for: "ref-vo", text: "Valor operação CP (R$, opcional)" }),
      el("input", { id: "ref-vo", name: "valor_operacao_credito_presumido_brl", type: "text", placeholder: "Ex.: 100000" }),
    ]),
    el("label", { className: "checkbox-row" }, [
      el("input", { type: "checkbox", name: "produtor_integrado" }),
      "Produtor integrado (Lei 13.288/2016)",
    ]),
  );

  form.appendChild(el("div", { className: "form-grid" }, formFields));
  form.appendChild(
    el("details", { className: "details-block mt-sm" }, [
      el("summary", { text: "Como funciona o cálculo do crédito presumido (art. 168)" }),
      el("p", {
        className: "small-muted mt-sm",
        text: "Pelo art. 168 da LC nº 214/2025, o crédito presumido do comprador PJ segue a fórmula CP = VO × C / (1 + C), sem arredondamento intermediário. Os percentuais oficiais de 2027 constam na Portaria Conjunta MF/CGIBS nº 17/2026.",
      }),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Simular enquadramento IBS/CBS" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    try {
      const res = calcularReformaRural(
        {
          tipo_pessoa: String(fd.get("tipo_pessoa")),
          receita_bruta_anual_brl: String(fd.get("receita_bruta_anual_brl") || "0"),
          percentual_vendas_b2b_coop_pct: String(fd.get("percentual_vendas_b2b_coop_pct") || "100"),
          insumos_tributados_anual_brl: String(fd.get("insumos_tributados_anual_brl") || "0"),
          regime_produto: String(fd.get("regime_produto")),
          credito_presumido_c_pct: String(fd.get("credito_presumido_c_pct") || "") || null,
          valor_operacao_credito_presumido_brl: String(fd.get("valor_operacao_credito_presumido_brl") || "") || null,
          produtor_integrado: fd.get("produtor_integrado") === "on",
        },
        appState.params,
        appState.version,
      );
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Enquadramento", humanizeSlug("reforma_status", res.enquadramento), `${fmtPctBr(res.percentual_limite_utilizado_pct)}% do corte`, true),
          makeKpi("Dispensa CNPJ técnico", res.dispensa_cnpj_aplicavel ? `Até ${formatDateBr(res.dispensa_cnpj_ate)}` : "Não aplicável", res.exige_cnpj_tecnico ? "Exige CNPJ técnico" : ""),
          makeKpi("Crédito presumido (op.)", res.credito_presumido_operacao_brl ? rFormatBrl(res.credito_presumido_operacao_brl) : rFormatBrl(res.credito_presumido_b2b_anual_brl), `C = ${fmtPctBr(res.credito_presumido_c_pct)}%`),
          makeKpi("Impacto líquido opção", rFormatBrl(res.impacto_liquido_opcao_brl), `Recomendação: ${humanizeSlug("reforma_rec", res.recomendacao_regime)}`),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "reforma-rural",
    title: "Reforma Tributária Rural (LC 214/2025)",
    resultTitle: "Enquadramento IBS / CBS",
    badgeText: "Acordo STF provisório",
    badgeClass: "badge badge-warn",
    form,
    resultBox,
    sessionBindings: {
      receita_bruta_anual: "receita_bruta_anual_brl",
    },
    onTriggerCompute: runCompute,
    onAfterHydrate: syncPresetFromInput,
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelCredito() {
  let reactiveCtrl = null;
  const resultBox = el("div", { className: "result-area", id: "result-credito-safra" });
  const form = el("form", { className: "panel" });
  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Plano Safra 2026/2027, PROAGRO & Garantia-Safra" }),
        el("p", { text: "Enquadramento PRONAF/PRONAMP/Empresarial, descontos sustentáveis, SAC/Price com carência e Garantia-Safra (gatilho 40%)." }),
      ]),
    ]),
  );

  form.appendChild(
    el("div", { className: "form-grid" }, [
      makeMuniPicker("cred", appState.selectedMuni, () => {
        if (reactiveCtrl) reactiveCtrl.trigger();
      }),
      el("div", { className: "field" }, [
        el("label", { for: "cred-area", text: "Área total (ha)" }),
        el("input", { id: "cred-area", name: "area_total_ha", type: "text", value: "40" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cred-rba", text: "Renda bruta anual (R$)" }),
        el("input", { id: "cred-rba", name: "renda_bruta_anual_brl", type: "text", value: "300000" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cred-pct", text: "% renda agropecuária" }),
        el("input", { id: "cred-pct", name: "pct_renda_agropecuaria", type: "text", value: "100" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cred-val", text: "Valor financiado (R$)" }),
        el("input", { id: "cred-val", name: "valor_financiado_brl", type: "text", value: "150000" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cred-prazo", text: "Prazo total (meses)" }),
        el("input", { id: "cred-prazo", name: "prazo_total_meses", type: "text", value: "36" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cred-car", text: "Carência (meses)" }),
        el("input", { id: "cred-car", name: "carencia_meses", type: "text", value: "6" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cred-sis", text: "Sistema" }),
        el("select", { id: "cred-sis", name: "sistema_amortizacao" }, [
          el("option", { value: "sac", text: "SAC (amortização constante)" }),
          el("option", { value: "price", text: "Price (parcela fixa)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cred-jur", text: "Juros na carência" }),
        el("select", { id: "cred-jur", name: "juros_na_carencia" }, [
          el("option", { value: "pagar", text: "Pagar na carência" }),
          el("option", { value: "capitalizar", text: "Capitalizar no saldo" }),
        ]),
      ]),
      el("label", { className: "checkbox-row" }, [el("input", { type: "checkbox", name: "possui_caf_ativo", checked: true }), "Possui CAF/DAP ativo"]),
      el("label", { className: "checkbox-row" }, [el("input", { type: "checkbox", name: "possui_car_validado" }), "CAR validado (-0,5 p.p.)"]),
      el("label", { className: "checkbox-row" }, [el("input", { type: "checkbox", name: "adota_praticas_sustentaveis" }), "Práticas sustentáveis (-0,5 p.p.)"]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Simular crédito e seguros" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const muni = getSelectedMuniFromForm(form);
    if (!muni) return showFormError(resultBox, new Error("Selecione um município IBGE válido."));
    const fd = new FormData(form);
    try {
      const res = calcularCreditoSafra(
        {
          code_muni: muni.code_muni,
          area_total_ha: String(fd.get("area_total_ha") || "0"),
          renda_bruta_anual_brl: String(fd.get("renda_bruta_anual_brl") || "0"),
          pct_renda_agropecuaria: String(fd.get("pct_renda_agropecuaria") || "100"),
          valor_financiado_brl: String(fd.get("valor_financiado_brl") || "0"),
          prazo_total_meses: Number(fd.get("prazo_total_meses") || 36),
          carencia_meses: Number(fd.get("carencia_meses") || 0),
          sistema_amortizacao: String(fd.get("sistema_amortizacao")),
          juros_na_carencia: String(fd.get("juros_na_carencia")),
          possui_caf_ativo: fd.get("possui_caf_ativo") === "on",
          possui_car_validado: fd.get("possui_car_validado") === "on",
          adota_praticas_sustentaveis: fd.get("adota_praticas_sustentaveis") === "on",
        },
        muni,
        appState.params,
        appState.version,
      );
      const s = res.simulacao;
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Enquadramento", res.enquadramento_plano_safra.toUpperCase(), s.linha_nome, true),
          makeKpi("Taxa efetiva a.a.", `${fmtPctBr(s.taxa_efetiva_anual_pct)}%`, `Mensal: ${fmtPctBr(s.taxa_efetiva_mensal_pct)}% a.m.`),
          makeKpi("Total de juros", rFormatBrl(s.total_juros_brl), `Total pago: ${rFormatBrl(s.total_pago_brl)}`),
          makeKpi("1ª parcela amort.", rFormatBrl(s.primeira_prestacao_amortizacao_brl), `Última: ${rFormatBrl(s.ultima_prestacao_brl)}`),
          makeKpi("Garantia-Safra", humanizeSlug("garantia_safra", res.garantia_safra.status_elegibilidade), res.garantia_safra.municipio_elegivel ? `Gatilho ${fmtPctBr(res.garantia_safra.gatilho_perda_pct)}% · Benefício ${rFormatBrl(res.garantia_safra.beneficio_valor_brl)}` : "Município fora do escopo"),
        ]),
      );

      // Cronograma resumido
      const rows = s.parcelas.slice(0, 12).map((p) =>
        el("tr", {}, [
          el("td", { text: `${p.mes}${p.em_carencia ? " (car.)" : ""}` }),
          el("td", { text: rFormatBrl(p.saldo_devedor_inicial_brl) }),
          el("td", { text: rFormatBrl(p.juros_mes_brl) }),
          el("td", { text: rFormatBrl(p.amortizacao_brl) }),
          el("td", { text: rFormatBrl(p.prestacao_brl) }),
          el("td", { text: rFormatBrl(p.saldo_devedor_final_brl) }),
        ]),
      );
      resultBox.appendChild(
        el("details", { className: "details-block", open: true }, [
          el("summary", { text: `Cronograma de amortização (primeiras ${Math.min(12, s.parcelas.length)} de ${s.parcelas.length} parcelas)` }),
          el("div", { className: "table-wrap" }, [
            el("table", {}, [
              el("thead", {}, el("tr", {}, ["Mês", "Saldo ini.", "Juros", "Amortização", "Prestação", "Saldo fim."].map((h) => el("th", { text: h })))),
              el("tbody", {}, rows),
            ]),
          ]),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
      const sisserBox = el("div", { className: "details-block mt-sm" });
      resultBox.appendChild(sisserBox);
      void loadSisserResumo()
        .then(({ manifest, data }) => {
          const rows = data[String(muni.code_muni)] || [];
          clear(sisserBox);
          if (manifest.status !== "ok" || rows.length === 0) {
            sisserBox.remove();
            return;
          }
          sisserBox.appendChild(
            el("p", {
              className: "small-muted",
              text: `Histórico agregado SISSER/PSR (${manifest.fonte}): ${rows.length} cultura(s) neste município.`,
            }),
          );
          sisserBox.appendChild(
            el(
              "ul",
              {},
              rows.slice(0, 6).map((item) =>
                el("li", {
                  text: `${item.cultura}: ${item.apolices_count} apólices · prêmio médio ${item.premio_medio_ha_brl ? `${rFormatBrl(item.premio_medio_ha_brl)}/ha` : "n/d"} · subvenção ${item.subvencao_media_pct ? `${fmtPctBr(item.subvencao_media_pct)}%` : "n/d"}`,
                }),
              ),
            ),
          );
        })
        .catch(() => {
          sisserBox.remove();
        });
      resultBox.appendChild(
        el("div", { className: "actions-row mt-sm" }, [
          el("button", {
            type: "button",
            className: "btn-secondary",
            text: "Abrir simulador completo do Garantia-Safra (Semiárido / 40%) →",
            onClick: () => switchTab("garantia-safra"),
          }),
        ]),
      );
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "credito-safra",
    title: "Plano Safra 2026/27 & PROAGRO",
    resultTitle: "Financiamento e PROAGRO",
    badgeText: "SAC & Price exato",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "area_total_ha",
      receita_bruta_anual: "renda_bruta_anual_brl",
    },
    onTriggerCompute: runCompute,
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelGarantiaSafra() {
  let reactiveCtrl = null;
  const gsParams = appState.params?.versions?.[appState.version]?.credito_safra?.garantia_safra || {};
  const estadosForaSudene = Array.isArray(gsParams.estados_fora_sudene) ? gsParams.estados_fora_sudene : ["AM"];
  const isMuniHabilitado = Boolean(
    appState.selectedMuni &&
      (appState.selectedMuni.sudene || estadosForaSudene.includes(appState.selectedMuni.uf)),
  );
  const defaultSudene = isMuniHabilitado
    ? appState.selectedMuni
    : appState.munis?.byCode.get(2303501) || appState.selectedMuni;
  const resultBox = el("div", { className: "result-area", id: "result-garantia-safra" });
  const form = el("form", { className: "panel" });
  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Garantia-Safra 2026/27 (Gatilho de Perda 40%)" }),
        el("p", {
          text: "Verifique elegibilidade no Semiárido/SUDENE ou Amazonas (AM), área plantada (0,6 a 5,0 ha), teto de 1,5 salário mínimo (excluindo aposentadoria rural) e gatilho de 40% (Lei nº 15.236/2025).",
        }),
      ]),
      el("span", { className: "badge", text: "Lei 15.236/2025" }),
    ]),
  );

  const muniPicker = makeMuniPicker("gs", defaultSudene, () => {
    if (reactiveCtrl) reactiveCtrl.trigger();
  });

  form.appendChild(
    el("div", { className: "form-grid" }, [
      muniPicker,
      el("div", { className: "field" }, [
        el("label", { for: "gs-area-total", text: "Área total do imóvel (ha, até 4 MF)" }),
        el("input", { id: "gs-area-total", name: "area_total_ha", type: "text", value: "12" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "gs-area-plant", text: "Área plantada coberta (ha, 0,6 a 5,0)" }),
        el("input", { id: "gs-area-plant", name: "area_plantada_garantia_safra_ha", type: "text", value: "2,5" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "gs-cultura", text: "Cultura plantada" }),
        el("select", { id: "gs-cultura", name: "cultura_garantia_safra" }, [
          el("option", { value: "Feijão", text: "Feijão", selected: true }),
          el("option", { value: "Milho", text: "Milho" }),
          el("option", { value: "Mandioca", text: "Mandioca" }),
          el("option", { value: "Arroz", text: "Arroz" }),
          el("option", { value: "Algodão", text: "Algodão" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "gs-renda", text: "Renda familiar mensal bruta (R$)" }),
        el("input", { id: "gs-renda", name: "renda_familiar_mensal_brl", type: "text", value: "2200,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "gs-apos", text: "Aposentadoria rural incluída na renda (R$, excluída do teto)" }),
        el("input", { id: "gs-apos", name: "aposentadoria_rural_mensal_brl", type: "text", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "gs-perda", text: "Perda municipal estimada (% — gatilho 40%)" }),
        el("input", { id: "gs-perda", name: "perda_municipal_estimada_pct", type: "text", value: "45" }),
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "possui_caf_ativo", checked: true }),
        "Possui CAF/DAP ativo de agricultor familiar (não informe o número)",
      ]),
    ]),
  );

  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Verificar Garantia-Safra" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const muni = getSelectedMuniFromForm(form);
    if (!muni) return showFormError(resultBox, new Error("Selecione um município IBGE válido."));
    const fd = new FormData(form);
    try {
      const optStr = (k) => {
        const v = String(fd.get(k) || "").trim();
        return v || null;
      };
      const res = calcularCreditoSafra(
        {
          code_muni: muni.code_muni,
          area_total_ha: String(fd.get("area_total_ha") || "0"),
          renda_bruta_anual_brl: "30000",
          pct_renda_agropecuaria: "100",
          possui_caf_ativo: fd.get("possui_caf_ativo") === "on",
          valor_financiado_brl: "5000",
          prazo_total_meses: 12,
          carencia_meses: 0,
          sistema_amortizacao: "sac",
          juros_na_carencia: "pagar",
          area_plantada_garantia_safra_ha: optStr("area_plantada_garantia_safra_ha"),
          renda_familiar_mensal_brl: optStr("renda_familiar_mensal_brl"),
          aposentadoria_rural_mensal_brl: optStr("aposentadoria_rural_mensal_brl") || "0",
          cultura_garantia_safra: optStr("cultura_garantia_safra"),
          perda_municipal_estimada_pct: optStr("perda_municipal_estimada_pct"),
        },
        muni,
        appState.params,
        appState.version,
      );
      const gs = res.garantia_safra;
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Situação Garantia-Safra",
            humanizeSlug("garantia_safra", gs.status_elegibilidade),
            `${muni.name}/${muni.uf} · ${gs.municipio_elegivel ? "Área SUDENE/habilitada" : "Fora da área habilitada"}`,
            gs.elegivel,
          ),
          makeKpi(
            "Benefício e cota do agricultor",
            rFormatBrl(gs.beneficio_valor_brl),
            `Adesão: ${rFormatBrl(gs.contribuicao_agricultor_brl)} (retorno ${gs.retorno_sobre_cota_agricultor || "—"}×)`,
          ),
          makeKpi(
            "Renda considerada",
            gs.renda_considerada_mensal_brl !== null ? rFormatBrl(gs.renda_considerada_mensal_brl) : "Pendente",
            `Teto 1,5 SM: ${rFormatBrl(gs.renda_max_mensal_brl)}${gs.provisional ? " [Provisório]" : ""}`,
          ),
          makeKpi(
            "Gatilho de perda municipal",
            gs.gatilho_acionado === true
              ? "Acionado (≥ 40%)"
              : gs.gatilho_acionado === false
                ? "Abaixo de 40%"
                : `Mínimo ${fmtPctBr(gs.gatilho_perda_pct)}%`,
            `Culturas: ${gs.culturas_cobertas.join(", ")}`,
          ),
        ]),
      );
      if (gs.municipio_elegivel) {
        resultBox.appendChild(
          el("div", {
            className: "alert-box is-info mt-sm",
            text: "Requisito institucional complementar: além dos critérios individuais acima, o município e o estado precisam ter aderido formalmente ao Fundo Garantia-Safra na safra vigente (Lei nº 10.420/2002; Lei nº 15.236/2025). Confirme na EMATER/ATER ou Secretaria Municipal de Agricultura.",
          }),
        );
      }
      if (gs.motivos_inelegibilidade.length > 0) {
        resultBox.appendChild(
          el("div", { className: "alert-box is-warn mt-sm" }, [
            el("strong", { text: "Pontos impeditivos identificados:" }),
            el("ul", {}, gs.motivos_inelegibilidade.map((m) => el("li", { text: m }))),
          ]),
        );
      }
      if (gs.criterios_pendentes.length > 0) {
        resultBox.appendChild(
          el("div", { className: "alert-box is-info mt-sm" }, [
            el("strong", { text: "Critérios pendentes de confirmação:" }),
            el("ul", {}, gs.criterios_pendentes.map((p) => el("li", { text: p }))),
          ]),
        );
      }
      const gsAlerts = (res.alertas || []).filter(
        (a) => typeof a === "string" && /garantia-safra|provis[oó]rio|sal[aá]rio m[ií]nimo|sudene|40%/i.test(a),
      );
      if (gsAlerts.length > 0) {
        const alertsEl = makeAlertsList(gsAlerts);
        if (alertsEl) resultBox.appendChild(alertsEl);
      } else if (gs.provisional) {
        resultBox.appendChild(
          el("div", {
            className: "alert-box is-warn mt-sm",
            text: "Parâmetro provisório (2027-01): o teto de 1,5 salário mínimo usa projeção provisória do salário mínimo 2027 até publicação do decreto oficial.",
          }),
        );
      }
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "garantia-safra",
    title: "Garantia-Safra (Gatilho 40%)",
    resultTitle: "Elegibilidade Garantia-Safra",
    badgeText: "Lei 15.236/2025",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "area_total_ha",
    },
    onTriggerCompute: runCompute,
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelTerra() {
  let reactiveCtrl = null;
  const resultBox = el("div", { className: "result-area", id: "result-terra-itr" });
  const form = el("form", { className: "panel" });
  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Terra, ITR, Módulos Fiscais & Código Florestal" }),
        el("p", { text: "Porte fundiário, Reserva Legal, consolidação art. 67 (≤ 4 MF), pequena gleba e matriz 6×5 do ITR." }),
      ]),
    ]),
  );

  form.appendChild(
    el("div", { className: "form-grid" }, [
      makeMuniPicker("terra", appState.selectedMuni, () => {
        if (reactiveCtrl) reactiveCtrl.trigger();
      }),
      el("div", { className: "field" }, [
        el("label", { for: "terra-area", text: "Área total (ha)" }),
        el("input", { id: "terra-area", name: "area_total_ha", type: "text", value: "500" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "terra-app", text: "Área APP/RL protegida (ha)" }),
        el("input", { id: "terra-app", name: "area_app_rl_protegida_ha", type: "text", value: "175" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "terra-util", text: "Área utilizada (ha)" }),
        el("input", { id: "terra-util", name: "area_utilizada_ha", type: "text", value: "300" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "terra-vtn", text: "VTN total (R$, opcional)" }),
        el("input", { id: "terra-vtn", name: "vtn_total_brl", type: "text", value: "5000000" }),
      ]),
      el("label", { className: "checkbox-row" }, [el("input", { type: "checkbox", name: "possui_outro_imovel" }), "Possui outro imóvel rural"]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Calcular ITR e Reserva Legal" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const muni = getSelectedMuniFromForm(form);
    if (!muni) return showFormError(resultBox, new Error("Selecione um município IBGE válido."));
    const fd = new FormData(form);
    try {
      const res = calcularTerraItr(
        {
          code_muni: muni.code_muni,
          area_total_ha: String(fd.get("area_total_ha") || "0"),
          area_app_rl_protegida_ha: String(fd.get("area_app_rl_protegida_ha") || "0"),
          area_utilizada_ha: String(fd.get("area_utilizada_ha") || "0"),
          vtn_total_brl: String(fd.get("vtn_total_brl") || "") || null,
          possui_outro_imovel: fd.get("possui_outro_imovel") === "on",
        },
        muni,
        appState.params,
        appState.version,
      );
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Módulos Fiscais", `${fmtPctBr(res.modulos_fiscais)} MF`, `Porte: ${humanizeSlug("porte", res.porte_fundiario)}`, true),
          makeKpi("Reserva Legal mín.", `${fmtPctBr(res.rl_percentual_obrigatorio)}%`, `${fmtPctBr(res.rl_area_obrigatoria_ha)} ha`),
          makeKpi("Grau de Utilização", `${fmtPctBr(res.grau_utilizacao_pct)}%`, `Alíquota ITR: ${fmtPctBr(res.aliquota_itr_pct)}%`),
          makeKpi("ITR devido", res.itr_devido_brl ? rFormatBrl(res.itr_devido_brl) : "n/a", res.pequena_gleba_imune ? "Imune (pequena gleba)" : res.vtnt_brl ? `VTNt: ${rFormatBrl(res.vtnt_brl)}` : ""),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
      const vtnBox = el("div", { className: "details-block mt-sm" });
      resultBox.appendChild(vtnBox);
      void loadVtnReferencia()
        .then(({ manifest, data }) => {
          const ref = data[String(muni.code_muni)];
          clear(vtnBox);
          if (manifest.status !== "ok" || !ref) {
            vtnBox.remove();
            return;
          }
          const apt = ref.aptidoes_brl_ha || {};
          vtnBox.appendChild(
            el("h3", {
              className: "section-subtitle",
              text: `Referência fiscal VTN/ITR (RFB${ref.ano_referencia ? ` · ${ref.ano_referencia}` : ""})`,
            }),
          );
          const refHa = apt.lavoura_aptidao_regular || apt.pastagem_plantada || apt.lavoura_aptidao_boa;
          if (refHa) {
            vtnBox.appendChild(
              el("button", {
                type: "button",
                className: "btn-secondary mt-sm",
                text: `Usar referência média (${rFormatBrl(refHa)}/ha)`,
                onClick: () => {
                  const areaInp = form.querySelector('[name="area_total_ha"]');
                  const vtnInp = form.querySelector('[name="vtn_total_brl"]');
                  if (!vtnInp) return;
                  try {
                    const areaRat = rat(String(areaInp?.value || "0"));
                    const refRat = rat(String(refHa));
                    if (rCmp(areaRat, R_ZERO) > 0 && rCmp(refRat, R_ZERO) > 0) {
                      vtnInp.value = rFixed(rMul(areaRat, refRat), 2).replace(".", ",");
                      if (reactiveCtrl) reactiveCtrl.trigger();
                    }
                  } catch {
                    // Ignora área inválida ao clicar na referência VTN
                  }
                },
              }),
            );
          }
          vtnBox.appendChild(
            el("ul", {}, [
              el("li", { text: `Lavoura aptidão boa: ${apt.lavoura_aptidao_boa ? `${rFormatBrl(apt.lavoura_aptidao_boa)}/ha` : "n/d"}` }),
              el("li", { text: `Lavoura aptidão regular: ${apt.lavoura_aptidao_regular ? `${rFormatBrl(apt.lavoura_aptidao_regular)}/ha` : "n/d"}` }),
              el("li", { text: `Lavoura aptidão restrita: ${apt.lavoura_aptidao_restrita ? `${rFormatBrl(apt.lavoura_aptidao_restrita)}/ha` : "n/d"}` }),
              el("li", { text: `Pastagem plantada: ${apt.pastagem_plantada ? `${rFormatBrl(apt.pastagem_plantada)}/ha` : "n/d"}` }),
              el("li", { text: `Silvicultura/pastagem natural: ${apt.silvicultura_pastagem_natural ? `${rFormatBrl(apt.silvicultura_pastagem_natural)}/ha` : "n/d"}` }),
              el("li", { text: `Preservação fauna/flora: ${apt.preservacao_fauna_flora ? `${rFormatBrl(apt.preservacao_fauna_flora)}/ha` : "n/d"}` }),
            ]),
          );
          vtnBox.appendChild(
            el("p", {
              className: "small-muted",
              text: "Referência fiscal de VTN informada à Receita Federal para o ITR — não representa avaliação de mercado ou laudo agronômico.",
            }),
          );
        })
        .catch(() => {
          vtnBox.remove();
        });
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "terra-itr",
    title: "Terra, ITR, Módulos Fiscais & CAR",
    resultTitle: "Porte, Reserva Legal e ITR",
    badgeText: "5.573 municípios",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "area_total_ha",
    },
    onTriggerCompute: runCompute,
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelIrpfLcdpr() {
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "irpf-lcdpr-result" });

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "IRPF Atividade Rural (Real vs. 20%) & LCDPR" }),
      el("span", { className: "badge", text: "Sem cadastro · Dados anônimos" }),
    ]),
  );
  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "irpf-receita", text: "Receita bruta anual (R$)" }),
        el("input", { id: "irpf-receita", name: "receita_bruta_anual", type: "text", value: "500000" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "irpf-despesas", text: "Despesas custeio/investimento (R$)" }),
        el("input", { id: "irpf-despesas", name: "despesas_custeio_investimento", type: "text", value: "450000" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "irpf-prejuizo", text: "Prejuízo acumulado anterior (R$)" }),
        el("input", { id: "irpf-prejuizo", name: "prejuizo_acumulado_anterior", type: "text", value: "0" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "irpf-outras", text: "Outras rendas tributáveis anuais (R$)" }),
        el("input", { id: "irpf-outras", name: "outras_rendas_tributaveis_anuais", type: "text", value: "0" }),
      ]),
      el("div", { className: "field", "data-show-when-checked": "exploracao_em_parceria_ou_condominio" }, [
        el("label", { for: "irpf-pct", text: "Participação (%) em parceria/condomínio" }),
        el("input", { id: "irpf-pct", name: "percentual_participacao_pct", type: "text", value: "100" }),
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "exploracao_em_parceria_ou_condominio" }),
        "Exploração em parceria ou condomínio",
      ]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Comparar Real vs. 20% e LCDPR" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    try {
      const res = calcularIrpfLcdpr(
        {
          receita_bruta_anual: String(fd.get("receita_bruta_anual") || "0"),
          despesas_custeio_investimento: String(fd.get("despesas_custeio_investimento") || "0"),
          prejuizo_acumulado_anterior: String(fd.get("prejuizo_acumulado_anterior") || "0"),
          outras_rendas_tributaveis_anuais: String(fd.get("outras_rendas_tributaveis_anuais") || "0"),
          exploracao_em_parceria_ou_condominio: fd.get("exploracao_em_parceria_ou_condominio") === "on",
          percentual_participacao_pct: String(fd.get("percentual_participacao_pct") || "100.00"),
          versao_normativa: appState.version,
        },
        appState.params,
        appState.version,
      );
      clear(resultBox);
      const opcaoLabel =
        res.opcao_mais_vantajosa === "resultado_real"
          ? "Resultado Real"
          : res.opcao_mais_vantajosa === "arbitramento_20"
            ? "Arbitramento 20%"
            : "Empate";
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Opção mais vantajosa", opcaoLabel, `Economia est.: ${rFormatBrl(res.economia_estimada_irpf_brl)}`, true),
          makeKpi("Base Resultado Real", rFormatBrl(res.base_tributavel_real_brl), `IRPF est.: ${rFormatBrl(res.irpf_real.imposto_devido_brl)}`),
          makeKpi("Base Arbitramento 20%", rFormatBrl(res.base_tributavel_arbitrada_brl), `IRPF est.: ${rFormatBrl(res.irpf_arbitrado.imposto_devido_brl)}`),
          makeKpi("LCDPR obrigatório?", res.lcdpr_obrigatorio ? "SIM (> R$ 4,8M)" : "Não pelo limite", `Receita indiv.: ${rFormatBrl(res.receita_produtor_brl)}`),
        ]),
      );
      const checkRows = res.checklist_despesas.map((item) =>
        el("tr", {}, [
          el("td", { text: item.item }),
          el("td", {}, [
            el("span", {
              className: item.dedutivel ? "badge" : "badge badge-warn",
              text: item.dedutivel ? "Dedutível" : "Não dedutível",
            }),
          ]),
          el("td", { text: item.regra_pratica }),
          el("td", { text: item.base_legal }),
        ]),
      );
      resultBox.appendChild(
        el("details", { className: "details-block", open: true }, [
          el("summary", { text: "Checklist educativo — regime de caixa rural (IN SRF nº 83/2001)" }),
          el("div", { className: "table-wrap" }, [
            el("table", {}, [
              el("thead", {}, [
                el("tr", {}, [
                  el("th", { text: "Despesa / Investimento" }),
                  el("th", { text: "Status" }),
                  el("th", { text: "Regra prática" }),
                  el("th", { text: "Base legal" }),
                ]),
              ]),
              el("tbody", {}, checkRows),
            ]),
          ]),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "irpf-lcdpr",
    title: "IRPF Rural (Real × 20%) & LCDPR",
    resultTitle: "Comparativo Real × 20%",
    badgeText: "LCDPR R$ 4,8M",
    form,
    resultBox,
    sessionBindings: {
      receita_bruta_anual: "receita_bruta_anual",
    },
    onTriggerCompute: runCompute,
  }).section;
}

function downloadIcsOffline(filename, content) {
  const blob = new Blob([content], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = el("a", { href: url, download: filename });
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function buildPanelCalendarioCampo() {
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "calendario-campo-result" });
  const ufs = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
    "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
  ];

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "Calendário Rural Offline (.ics para celular)" }),
      el("span", { className: "badge", text: "Sem cadastro · Dados anônimos" }),
    ]),
  );
  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "cal-ano", text: "Ano-calendário" }),
        el("select", { id: "cal-ano", name: "ano_calendario" }, [
          el("option", { value: "2027", text: "2027", selected: true }),
          el("option", { value: "2026", text: "2026" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cal-perfil", text: "Perfil do produtor" }),
        el("select", { id: "cal-perfil", name: "perfil_produtor" }, [
          el("option", { value: "pf_contribuinte", text: "PF Contribuinte Individual", selected: true }),
          el("option", { value: "pj_rural", text: "PJ Rural" }),
          el("option", { value: "segurado_especial", text: "Segurado Especial" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cal-uf", text: "UF" }),
        el(
          "select",
          { id: "cal-uf", name: "uf" },
          ufs.map((uf) => el("option", { value: uf, text: uf, selected: uf === "MG" })),
        ),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cal-receita", text: "Receita bruta anual (R$)" }),
        el("input", { id: "cal-receita", name: "receita_bruta_anual", type: "text", value: "0" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "cal-dias", text: "Dias de antecedência (alarme)" }),
        el("input", { id: "cal-dias", name: "dias_antecedencia", type: "number", min: "0", max: "60", value: "7" }),
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "possui_empregados" }),
        "Possui empregados (12 vencimentos eSocial)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "participa_garantia_safra" }),
        "Participa do Garantia-Safra",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "incluir_vespera", checked: true }),
        "Incluir alerta na véspera (1 dia antes)",
      ]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Gerar Calendário Rural" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    try {
      const anoSel = Number(fd.get("ano_calendario") || "2027");
      const res = gerarCalendarioCampo(
        {
          ano_calendario: anoSel,
          perfil_produtor: String(fd.get("perfil_produtor") || "pf_contribuinte"),
          receita_bruta_anual: String(fd.get("receita_bruta_anual") || "0"),
          possui_empregados: fd.get("possui_empregados") === "on",
          participa_garantia_safra: fd.get("participa_garantia_safra") === "on",
          uf: String(fd.get("uf") || "MG"),
          dias_antecedencia: Number(fd.get("dias_antecedencia") || "7"),
          incluir_vespera: fd.get("incluir_vespera") === "on",
          versao_normativa: anoSel === 2026 ? "2026-12" : appState.version,
        },
        appState.params,
        anoSel === 2026 ? "2026-12" : appState.version,
      );
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Total de eventos", String(res.total_eventos), `Ano ${res.ano_calendario}`, true),
          makeKpi("Marcos críticos", String(res.eventos_criticos), "Prioridade máxima"),
          makeKpi("Perfil", humanizeSlug("calendar_profile", res.perfil_produtor), `UF: ${res.uf}`),
          makeKpi("Agenda para celular", "Google · Apple · Outlook", res.provisional ? "Contém marcos provisórios" : "Base consolidada"),
        ]),
      );
      resultBox.appendChild(
        el("div", { className: "actions-row mt-sm" }, [
          el("button", {
            type: "button",
            className: "btn-primary",
            text: `Baixar ${res.ics_filename}`,
            onClick: () => downloadIcsOffline(res.ics_filename, res.ics_content),
          }),
        ]),
      );
      const rows = res.eventos.map((item) =>
        el("tr", {}, [
          el("td", { text: formatDateBr(item.data_limite) }),
          el("td", {}, [
            el("span", {
              className: item.criticidade === "critica" ? "badge badge-warn" : "badge",
              text: humanizeSlug("calendar_priority", item.criticidade),
            }),
          ]),
          el("td", { text: item.titulo }),
          el("td", { text: item.base_legal }),
        ]),
      );
      resultBox.appendChild(
        el("div", { className: "table-wrap mt-sm" }, [
          el("table", {}, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", { text: "Data limite" }),
                el("th", { text: "Criticidade" }),
                el("th", { text: "Evento" }),
                el("th", { text: "Base legal" }),
              ]),
            ]),
            el("tbody", {}, rows),
          ]),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "calendario-campo",
    title: "Calendário Rural Offline (.ics)",
    resultTitle: "Prazos e agenda offline",
    badgeText: "Exporta .ics",
    form,
    resultBox,
    sessionBindings: {
      uf: "uf",
      receita_bruta_anual: "receita_bruta_anual",
    },
    onTriggerCompute: runCompute,
  }).section;
}

function parseFormStrictInt(raw, label) {
  const s = String(raw ?? "").trim();
  if (!s || !/^\d+$/.test(s)) {
    throw new Error(`Informe um número inteiro válido em ${label}.`);
  }
  return Number(s);
}

function buildPanelSeguradoEspecial() {
  let reactiveCtrl = null;
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "segurado-especial-result", className: "result-area", "aria-live": "polite" });

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Segurado Especial & Aposentadoria Rural" }),
        el("p", {
          text: "Verifique enquadramento no limite de 4 módulos fiscais, auxílio eventual, atividade urbana e idade/carência rural (Lei nº 8.213/1991).",
        }),
      ]),
      el("span", { className: "badge", text: "Lei nº 8.213/1991" }),
    ]),
  );
  form.appendChild(
    el("div", { className: "form-grid" }, [
      makeMuniPicker("se", appState.selectedMuni, () => {
        if (reactiveCtrl) reactiveCtrl.trigger();
      }),
      el("div", { className: "field" }, [
        el("label", { for: "se-area", text: "Área total explorada (ha)" }),
        el("input", { id: "se-area", name: "area_total_ha", type: "text", value: "100" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "se-pessoas-dia", text: "Auxílio eventual (pessoas-dia/ano)" }),
        el("input", { id: "se-pessoas-dia", name: "pessoas_dia_eventual_ano", type: "number", min: "0", max: "3650", value: "0" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "se-dias-urbanos", text: "Atividade urbana remunerada (dias/ano)" }),
        el("input", { id: "se-dias-urbanos", name: "dias_atividade_urbana_ano", type: "number", min: "0", max: "365", value: "0" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "se-sexo", text: "Regra etária (aposentadoria rural)" }),
        el("select", { id: "se-sexo", name: "sexo" }, [
          el("option", { value: "F", text: "Mulher (mín. 55 anos)", selected: true }),
          el("option", { value: "M", text: "Homem (mín. 60 anos)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "se-idade", text: "Idade atual (anos)" }),
        el("input", { id: "se-idade", name: "idade_anos", type: "number", min: "16", max: "120", value: "55" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "se-anos-rural", text: "Anos em atividade rural" }),
        el("input", { id: "se-anos-rural", name: "anos_atividade_rural", type: "number", min: "0", max: "100", value: "15" }),
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "possui_caf_ativa", checked: true }),
        "Possui cadastro familiar rural ativo (não informe o número)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "possui_empregado_permanente" }),
        "Possui empregado permanente",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "possui_cnpj_ou_empresa" }),
        "Possui registro empresarial ou sociedade (não informe o número)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "outra_fonte_renda_descaracterizante" }),
        "Outra fonte de renda fora das exceções legais",
      ]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Avaliar enquadramento" }),
      el("a", {
        className: "btn-secondary",
        href: "https://vstiago.github.io/direitos-br/inss/",
        text: "Simulador geral INSS (direitos-br)",
      }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const muni = getSelectedMuniFromForm(form);
    if (!muni) return showFormError(resultBox, new Error("Selecione um município válido na lista offline."));
    const fd = new FormData(form);
    try {
      const res = avaliarSeguradoEspecial(
        {
          codigo_ibge: String(muni.code_muni),
          area_total_ha: String(fd.get("area_total_ha") || ""),
          pessoas_dia_eventual_ano: parseFormStrictInt(fd.get("pessoas_dia_eventual_ano"), "pessoas-dia"),
          possui_empregado_permanente: fd.get("possui_empregado_permanente") === "on",
          dias_atividade_urbana_ano: parseFormStrictInt(fd.get("dias_atividade_urbana_ano"), "dias urbanos"),
          possui_cnpj_ou_empresa: fd.get("possui_cnpj_ou_empresa") === "on",
          outra_fonte_renda_descaracterizante: fd.get("outra_fonte_renda_descaracterizante") === "on",
          sexo: String(fd.get("sexo") || "F"),
          idade_anos: parseFormStrictInt(fd.get("idade_anos"), "idade"),
          anos_atividade_rural: parseFormStrictInt(fd.get("anos_atividade_rural"), "anos de atividade rural"),
          possui_caf_ativa: fd.get("possui_caf_ativa") === "on",
          versao_normativa: appState.version,
        },
        muni,
        appState.params,
        appState.version,
      );
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Enquadramento",
            res.enquadrado ? "Enquadrado" : "Desenquadrado",
            `${res.municipio_nome}/${res.uf}`,
            res.enquadrado,
          ),
          makeKpi(
            "Limite de 4 módulos fiscais",
            `${String(res.limite_4_mf_ha).replace(".", ",")} ha`,
            `${String(res.modulos_fiscais_exibicao).replace(".", ",")} MF · ${res.dentro_limite_4_mf ? "dentro do limite" : "acima do limite"}`,
          ),
          makeKpi(
            "Aposentadoria por idade rural",
            res.elegivel_aposentadoria_rural ? "Elegível*" : "Ainda não elegível",
            `Mín.: ${res.idade_minima_aposentadoria} anos / ${res.meses_carencia_exigidos} meses`,
          ),
          makeKpi(
            "Faltante (regra rural)",
            `${res.anos_faltantes_idade} ano(s) idade`,
            `${res.anos_faltantes_tempo} ano(s) de atividade rural`,
          ),
        ]),
      );
      resultBox.appendChild(
        el("div", { className: "alert-box is-info mt-sm" }, [
          el("strong", { text: "Atendimento oficial do INSS: " }),
          "Para requerer aposentadoria rural, tirar dúvidas sobre autodeclaração rural ou agendar perícia, ligue para a Central do INSS no ",
          el("a", { href: "tel:135", text: "135 (ligação gratuita)" }),
          " ou compare regras híbridas no ",
          el("a", {
            href: res.cross_link_direitos_br,
            text: "simulador geral INSS do direitos-br",
          }),
          ".",
        ]),
      );
      if (res.riscos_descaracterizacao.length > 0) {
        resultBox.appendChild(
          el("details", { className: "details-block", open: true }, [
            el("summary", { text: "Fatores de risco ou descaracterização identificados" }),
            el("ul", {}, res.riscos_descaracterizacao.map((r) => el("li", { text: humanizeErrorFields(r) }))),
          ]),
        );
      }
      resultBox.appendChild(
        el("details", { className: "details-block", open: true }, [
          el("summary", { text: "Compatibilidade com políticas públicas (CAF, PRONAF, PAA, FUNRURAL)" }),
          el("ul", {}, res.compatibilidade_politicas.map((p) => el("li", { text: humanizeErrorFields(p) }))),
        ]),
      );
      resultBox.appendChild(
        el("details", { className: "details-block" }, [
          el("summary", { text: "Lista educativa de provas materiais (não envie documentos)" }),
          el("ul", {}, res.checklist_provas.map((c) => el("li", { text: c }))),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "segurado-especial",
    title: "Segurado Especial & Aposentadoria Rural",
    resultTitle: "Enquadramento e aposentadoria",
    badgeText: "INSS · 135",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "area_total_ha",
    },
    onTriggerCompute: runCompute,
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelTrabalhoRural() {
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "trabalho-rural-result", className: "result-area", "aria-live": "polite" });

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Trabalho Rural — Adicional Noturno & Safra" }),
        el("p", {
          text: "Adicional noturno rural de 25% (hora cheia de 60 min), tetos de moradia/alimentação sobre o salário mínimo e verbas proporcionais de contrato de safra (Lei nº 5.889/1973).",
        }),
      ]),
      el("span", { className: "badge", text: "Lei nº 5.889/1973" }),
    ]),
  );
  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "tr-atividade", text: "Atividade rural" }),
        el("select", { id: "tr-atividade", name: "tipo_atividade" }, [
          el("option", { value: "lavoura", text: "Lavoura (21h00 às 05h00)", selected: true }),
          el("option", { value: "pecuaria", text: "Pecuária (20h00 às 04h00)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "tr-salario", text: "Salário-base mensal (R$)" }),
        el("input", { id: "tr-salario", name: "salario_base_mensal", type: "text", value: "2200,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "tr-horas", text: "Horas noturnas no mês (hora cheia 60 min)" }),
        el("input", { id: "tr-horas", name: "horas_noturnas_mes", type: "text", value: "40" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "tr-divisor", text: "Divisor mensal de horas" }),
        el("input", { id: "tr-divisor", name: "divisor_horas_mes", type: "number", min: "100", max: "300", value: "220" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "tr-moradia", text: "Desconto moradia (% do salário mínimo)" }),
        el("input", { id: "tr-moradia", name: "desconto_moradia_pct", type: "text", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "tr-alimentacao", text: "Desconto alimentação (% do salário mínimo)" }),
        el("input", { id: "tr-alimentacao", name: "desconto_alimentacao_pct", type: "text", value: "0,00" }),
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "contrato_safra" }),
        "Estimar verbas de contrato de safra",
      ]),
      el("div", { className: "field", "data-show-when-checked": "contrato_safra" }, [
        el("label", { for: "tr-meses-safra", text: "Duração da safra (meses)" }),
        el("input", { id: "tr-meses-safra", name: "meses_safra", type: "number", min: "1", max: "24", value: "4" }),
      ]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Calcular verbas rurais" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    const isSafra = fd.get("contrato_safra") === "on";
    try {
      const res = calcularTrabalhoRural(
        {
          tipo_atividade: String(fd.get("tipo_atividade") || "lavoura"),
          salario_base_mensal: String(fd.get("salario_base_mensal") || ""),
          horas_noturnas_mes: String(fd.get("horas_noturnas_mes") || "0"),
          divisor_horas_mes: parseFormStrictInt(fd.get("divisor_horas_mes"), "divisor de horas"),
          contrato_safra: isSafra,
          meses_safra: isSafra ? parseFormStrictInt(fd.get("meses_safra") || "1", "meses da safra") : 0,
          desconto_moradia_pct: String(fd.get("desconto_moradia_pct") || "0"),
          desconto_alimentacao_pct: String(fd.get("desconto_alimentacao_pct") || "0"),
          versao_normativa: appState.version,
        },
        appState.params,
        appState.version,
      );
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Adicional noturno mensal",
            rFormatBrl(res.total_adicional_noturno_mes),
            `${fmtPctBr(res.adicional_noturno_pct)}% · ${res.janela_noturna_label}`,
            true,
          ),
          makeKpi(
            "Hora noturna total",
            rFormatBrl(res.valor_hora_noturna_total),
            `Normal ${rFormatBrl(res.valor_hora_normal)} + adicional ${rFormatBrl(res.valor_adicional_por_hora)}`,
          ),
          makeKpi(
            "Teto moradia (sobre SM)",
            rFormatBrl(res.teto_moradia_valor),
            `Desconto: ${rFormatBrl(res.desconto_moradia_valor)}${res.desconto_moradia_excede_limite ? " · EXCEDE" : ""}`,
          ),
          makeKpi(
            "Teto alimentação (sobre SM)",
            rFormatBrl(res.teto_alimentacao_valor),
            `Desconto: ${rFormatBrl(res.desconto_alimentacao_valor)}${res.desconto_alimentacao_excede_limite ? " · EXCEDE" : ""}`,
          ),
        ]),
      );
      if (res.estimativa_safra) {
        const s = res.estimativa_safra;
        resultBox.appendChild(
          el("details", { className: "details-block mt-sm", open: true }, [
            el("summary", { text: `Estimativa contrato de safra (${s.meses_safra} mês/es)` }),
            el("div", { className: "kpi-grid mt-sm" }, [
              makeKpi("FGTS mensal", rFormatBrl(s.fgts_mensal_brl), `${fmtPctBr(s.fgts_pct)}% sobre remuneração`),
              makeKpi("FGTS total na safra", rFormatBrl(s.fgts_total_safra_brl), "Sem multa de 40% no término normal"),
              makeKpi("13º proporcional", rFormatBrl(s.decimo_terceiro_prop_brl), "Regra de fração ≥ 15 dias"),
              makeKpi("Férias + 1/3 prop.", rFormatBrl(s.ferias_mais_terco_prop_brl), `Total est.: ${rFormatBrl(s.total_estimado_rescisao_normal_brl)}`),
            ]),
            el("p", { className: "small-muted mt-sm", text: s.nota_multa_fgts }),
            el("p", { className: "small-muted mt-xs", text: s.nota_avos }),
          ]),
        );
      }
      resultBox.appendChild(
        el("details", { className: "details-block mt-sm" }, [
          el("summary", { text: "Diferença entre adicional noturno rural e urbano (CLT)" }),
          el("p", { className: "small-muted mt-xs", text: res.comparativo_urbano_nota }),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "trabalho-rural",
    title: "Trabalho Rural & Contrato de Safra",
    resultTitle: "Adicional noturno, tetos e safra",
    badgeText: "25% · Hora 60 min",
    form,
    resultBox,
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelComprasPublicas() {
  const UFS = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
    "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
  ];
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "compras-publicas-result" });
  const defaultUf = appState.selectedMuni?.uf || "MG";

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "Compras Públicas — PNAE (45%), PAA & Radar PNCP Rural" }),
      el("span", { className: "badge", text: "Sem cadastro · Dados anônimos" }),
    ]),
  );
  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "pp-perfil", text: "Perfil do fornecedor familiar" }),
        el("select", { id: "pp-perfil", name: "perfil_fornecedor" }, [
          el("option", { value: "individual", text: "Agricultor individual (CAF ativa)", selected: true }),
          el("option", { value: "grupo_informal", text: "Grupo informal" }),
          el("option", { value: "grupo_formal", text: "Grupo formal (cooperativa/associação)" }),
        ]),
      ]),
      el("div", { className: "field", "data-show-when": "perfil_fornecedor=grupo_informal,grupo_formal" }, [
        el("label", { for: "pp-agris", text: "Nº de agricultores com CAF ativa" }),
        el("input", { id: "pp-agris", name: "numero_agricultores_caf", type: "number", min: "1", max: "10000", value: "1" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pp-entidades", text: "Nº de entidades executoras (municípios/escolas)" }),
        el("input", { id: "pp-entidades", name: "num_entidades_executoras", type: "number", min: "1", max: "100", value: "1" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pp-recurso", text: "Recurso federal FNDE anual da entidade (R$)" }),
        el("input", { id: "pp-recurso", name: "recurso_federal_entidade_anual", type: "text", inputmode: "decimal", value: "200000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pp-preco", text: "Preço convencional de referência (R$/kg)" }),
        el("input", { id: "pp-preco", name: "preco_convencional_kg", type: "text", inputmode: "decimal", value: "10,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pp-uf", text: "UF para consulta PNCP rural" }),
        el(
          "select",
          { id: "pp-uf", name: "uf" },
          UFS.map((u) => el("option", { value: u, text: u, selected: u === defaultUf })),
        ),
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "producao_organica_agroecologica" }),
        "Produção orgânica ou agroecológica (até +30%)",
      ]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Simular PNAE, PAA e editais" }),
    ]),
  );

  const runCompute = async () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    const uf = String(fd.get("uf") || "MG").trim().toUpperCase();
    try {
      let pncpContext = { status: "aguardando_coleta", gerado_em: "", editais: [], total_uf: 0 };
      try {
        const loaded = await loadPncpShardForUf(uf);
        pncpContext = {
          status: loaded.manifest.status,
          gerado_em: loaded.manifest.gerado_em,
          editais: loaded.editais,
          total_uf: loaded.total_uf,
        };
      } catch {
        pncpContext = { status: "aguardando_coleta", gerado_em: "", editais: [], total_uf: 0 };
      }

      const res = simularPnaePaa(
        {
          perfil_fornecedor: String(fd.get("perfil_fornecedor") || "individual"),
          numero_agricultores_caf: parseFormStrictInt(fd.get("numero_agricultores_caf") || "1", "nº de agricultores CAF"),
          num_entidades_executoras: parseFormStrictInt(fd.get("num_entidades_executoras"), "nº de entidades executoras"),
          recurso_federal_entidade_anual: String(fd.get("recurso_federal_entidade_anual") || "0"),
          preco_convencional_kg: String(fd.get("preco_convencional_kg") || "0"),
          producao_organica_agroecologica: fd.get("producao_organica_agroecologica") === "on",
          uf,
          versao_normativa: appState.version,
        },
        appState.params,
        appState.version,
        pncpContext,
      );
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Cota mínima PNAE (45%)",
            rFormatBrl(res.pnae_cota_minima_brl),
            `Antes (30%): ${rFormatBrl(res.pnae_cota_historica_brl)} (+${rFormatBrl(res.pnae_diferenca_evolucao_brl)})`,
            true,
          ),
          makeKpi(
            "Teto de venda PNAE",
            rFormatBrl(res.pnae_teto_venda_total_brl),
            `${res.numero_agricultores_considerado} CAF × ${res.num_entidades_executoras} entidade(s)`,
          ),
          makeKpi(
            "Preço máx. ref. (kg)",
            rFormatBrl(res.preco_max_referencial_kg_brl),
            res.producao_organica_agroecologica
              ? `Inclui até +${fmtPctBr(res.pnae_acrescimo_organicos_max_pct)}% orgânico`
              : "Sem acréscimo orgânico",
          ),
          makeKpi(
            "PAA CDS individual (ref.)",
            rFormatBrl(res.paa_teto_cds_individual_anual_brl),
            "Referência anual (Lei nº 14.628/2023)",
          ),
        ]),
      );

      resultBox.appendChild(
        el("details", { className: "details-block mt-sm", open: true }, [
          el("summary", { text: `Radar PNCP Rural — ${res.uf}` }),
          el("p", { className: "small-muted mt-xs", text: res.pncp_status_mensagem }),
          ...(res.editais_pncp.length > 0
            ? [
                el(
                  "ul",
                  { className: "mt-xs" },
                  res.editais_pncp.slice(0, 15).map((ed) =>
                    el("li", {}, [
                      el("strong", { text: `[${ed.mun || ed.uf}] ${ed.mod_label} ` }),
                      el("span", {
                        text: `— ${ed.val ? rFormatBrl(ed.val) : "valor não informado"} · encerra ${formatDateBr(String(ed.fim || "").slice(0, 10))}: ${ed.obj} `,
                      }),
                      ...(String(ed.url || "").startsWith("https://")
                        ? [el("a", { href: ed.url, rel: "noopener noreferrer", text: "Ver no PNCP" })]
                        : []),
                    ]),
                  ),
                ),
              ]
            : []),
        ]),
      );

      resultBox.appendChild(
        el("details", { className: "details-block mt-sm", open: false }, [
          el("summary", { text: "Checklist documental PNAE/PAA (educativo)" }),
          el("ul", {}, res.checklist_documental.map((c) => el("li", { text: c }))),
        ]),
      );

      resultBox.appendChild(
        el("p", { className: "small-muted mt-sm" }, [
          "Para consultar outros direitos e benefícios sociais ligados ao PAA, acesse o ",
          el("a", {
            href: res.cross_link_direitos_br,
            rel: "noopener noreferrer",
            text: "portal direitos-br",
          }),
          ".",
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  let activeView = appState.activeMode === "pncp" ? "pncp" : "pnae";
  const btnPnae = el("button", {
    type: "button",
    className: "mode-toggle-btn",
    "aria-pressed": activeView === "pnae" ? "true" : "false",
    text: "Simulador PNAE 45% & PAA",
  });
  const btnPncp = el("button", {
    type: "button",
    className: "mode-toggle-btn",
    "aria-pressed": activeView === "pncp" ? "true" : "false",
    text: "Radar Editais PNCP",
  });
  const modeBar = el("div", { className: "mode-toggle", role: "group", "aria-label": "Visão de Compras Públicas" }, [
    btnPnae,
    btnPncp,
  ]);
  const applyModeFocus = (mode) => {
    activeView = mode;
    btnPnae.setAttribute("aria-pressed", mode === "pnae" ? "true" : "false");
    btnPncp.setAttribute("aria-pressed", mode === "pncp" ? "true" : "false");
    if (mode === "pncp") {
      const ufEl = form.querySelector("#pp-uf");
      if (ufEl && typeof ufEl.focus === "function") ufEl.focus();
    }
  };
  btnPnae.addEventListener("click", () => applyModeFocus("pnae"));
  btnPncp.addEventListener("click", () => applyModeFocus("pncp"));

  const enhanced = wrapReactivePanel({
    slug: "compras-publicas",
    title: "Compras Públicas (PNAE 45%, PAA & PNCP)",
    resultTitle: "Cota 45%, Tetos e Radar PNCP",
    badgeText: "Lei 15.226/2025",
    form,
    resultBox,
    sessionBindings: {
      uf: "uf",
    },
    onTriggerCompute: () => {
      void runCompute();
    },
  });
  enhanced.formCol.prepend(modeBar);
  return enhanced.section;
}

function buildPanelPgpmPgpaf() {
  const UFS = [
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
    "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
  ];
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "pgpm-pgpaf-result" });
  const defaultUf = appState.selectedMuni?.uf || "BA";
  const catalog = appState.params?.pgpm_pgpaf || null;
  const meta = catalog?.pgpaf_meta || null;
  const pgpafMap = listarProdutosPgpaf(appState.params);
  const pgpmMap = listarProdutosPgpm(appState.params);
  const pgpafProds = Object.keys(pgpafMap);
  const pgpmProds = Object.keys(pgpmMap);

  const vigenciaTxt = meta
    ? `${formatDateBr(meta.vigencia_inicio)} a ${formatDateBr(meta.vigencia_fim)} (ref. ${meta.mes_referencia_precos})`
    : "10/12/2026 a 09/01/2027 (ref. 2026-11)";

  const ufSelect = el(
    "select",
    { id: "pg-uf", name: "uf" },
    UFS.map((u) => el("option", { value: u, text: u, selected: u === defaultUf })),
  );
  const prodPgpafSelect = el("select", { id: "pg-prod-pgpaf", name: "produto_pgpaf" });
  const prodPgpmSelect = el("select", { id: "pg-prod-pgpm", name: "produto_pgpm" });
  const oesteBaRow = el("label", { className: "checkbox-row" }, [
    el("input", { type: "checkbox", name: "oeste_ba", id: "pg-oeste-ba" }),
    "Imóvel localizado no Oeste da Bahia (faixa regional PGPM)",
  ]);

  function refreshProductOptions() {
    const uf = ufSelect.value || defaultUf;
    const prevPgpaf = prodPgpafSelect.value;
    clear(prodPgpafSelect);
    const matching = pgpafProds.filter((p) => p !== "Cesta de produtos" && pgpafMap[p].includes(uf));
    const others = pgpafProds.filter((p) => p !== "Cesta de produtos" && !pgpafMap[p].includes(uf));
    prodPgpafSelect.appendChild(el("option", { value: "", text: "— Selecionar produto —" }));
    if (matching.length > 0) {
      const grp = el("optgroup", { label: `Listados na Portaria para ${uf}` });
      for (const p of matching) grp.appendChild(el("option", { value: p, text: p }));
      prodPgpafSelect.appendChild(grp);
    }
    if (others.length > 0) {
      const grp = el("optgroup", { label: "Outros produtos da Portaria (bônus 0% nesta UF)" });
      for (const p of others) grp.appendChild(el("option", { value: p, text: p }));
      prodPgpafSelect.appendChild(grp);
    }
    if (prevPgpaf && [...prodPgpafSelect.options].some((o) => o.value === prevPgpaf)) {
      prodPgpafSelect.value = prevPgpaf;
    } else if (matching.length > 0) {
      prodPgpafSelect.value = matching[0];
    }

    const prevPgpm = prodPgpmSelect.value;
    clear(prodPgpmSelect);
    prodPgpmSelect.appendChild(el("option", { value: "", text: "— Opcional: comparar PGPM —" }));
    for (const p of pgpmProds) {
      if (pgpmMap[p].includes(uf) || (uf === "BA" && ["Milho", "Sorgo", "Feijão Cores", "Feijão Preto", "Algodão em caroço", "Algodão em pluma"].includes(p))) {
        prodPgpmSelect.appendChild(el("option", { value: p, text: p }));
      }
    }
    if (prevPgpm && [...prodPgpmSelect.options].some((o) => o.value === prevPgpm)) {
      prodPgpmSelect.value = prevPgpm;
    }
    oesteBaRow.style.display = uf === "BA" ? "" : "none";
  }

  refreshProductOptions();
  ufSelect.addEventListener("change", refreshProductOptions);

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "Simulador PGPAF & Comparador PGPM" }),
      el("span", { className: "badge", text: "Nada sai do seu aparelho" }),
    ]),
  );
  form.appendChild(
    el("p", {
      className: "small-muted mb-sm",
      text: `Vigência PGPAF: ${vigenciaTxt} — ${meta?.portaria || "Portaria SAF/MDA nº 380/2026"}. PGPM Safra 2026/2027: Portarias MAPA nº 934/2026 e nº 895/2026.`,
    }),
  );

  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "pg-uf", text: "UF" }),
        ufSelect,
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-mod", text: "Modalidade Pronaf" }),
        el("select", { id: "pg-mod", name: "modalidade" }, [
          el("option", { value: "custeio", text: "Custeio (teto R$ 5.000,00/ano)", selected: true }),
          el("option", { value: "investimento", text: "Investimento (teto R$ 2.000,00/ano)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-prod-pgpaf", text: "Produto principal (PGPAF)" }),
        prodPgpafSelect,
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-parcela", text: "Valor da parcela (R$)" }),
        el("input", { id: "pg-parcela", name: "valor_parcela_brl", type: "text", inputmode: "decimal", value: "10000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-proagro", text: "Redução prévia Proagro Mais (R$)" }),
        el("input", { id: "pg-proagro", name: "reducao_proagro_mais_brl", type: "text", inputmode: "decimal", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-adimp", text: "Bônus de adimplência prévio (R$)" }),
        el("input", { id: "pg-adimp", name: "reducao_bonus_adimplencia_brl", type: "text", inputmode: "decimal", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-usado", text: "Desconto PGPAF já usado no ano (R$)" }),
        el("input", { id: "pg-usado", name: "bonus_ja_utilizado_ano_brl", type: "text", inputmode: "decimal", value: "0,00" }),
      ]),
      el("div", { className: "field", "data-show-when": "modalidade=investimento" }, [
        el("label", { for: "pg-part", text: "% do produto na renda (investimento)" }),
        el("input", { id: "pg-part", name: "participacao_produto_renda_pct", type: "text", inputmode: "decimal", value: "100,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-linha", text: "Linha do Pronaf" }),
        el("select", { id: "pg-linha", name: "linha_pronaf" }, [
          el("option", { value: "tradicional", text: "Pronaf Tradicional / Custeio", selected: true }),
          el("option", { value: "mais_alimentos", text: "Pronaf Mais Alimentos" }),
          el("option", { value: "agroecologia", text: "Pronaf Agroecologia" }),
          el("option", { value: "eco", text: "Pronaf Eco" }),
          el("option", { value: "mulher", text: "Pronaf Mulher" }),
          el("option", { value: "jovem", text: "Pronaf Jovem" }),
          el("option", { value: "a", text: "Pronaf A" }),
          el("option", { value: "a_c", text: "Pronaf A/C" }),
          el("option", { value: "b", text: "Pronaf B" }),
          el("option", { value: "agroindustria", text: "Pronaf Agroindústria (vedado)" }),
          el("option", { value: "floresta", text: "Pronaf Floresta (vedado)" }),
          el("option", { value: "cotas_partes", text: "Pronaf Cotas-Partes (vedado)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pg-rec-pgpaf", text: "Preço recebido PGPAF (opcional, R$/un.)" }),
        el("input", { id: "pg-rec-pgpaf", name: "preco_recebido_pgpaf_brl", type: "text", inputmode: "decimal", placeholder: "ex.: 18,50" }),
      ]),
      el("label", { className: "checkbox-row", "data-show-when": "modalidade=investimento" }, [
        el("input", { type: "checkbox", name: "usar_cesta_investimento" }),
        "Usar cesta oficial de 4 produtos no investimento (Feijão, Milho, Leite, Mandioca)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "possui_caf_ativo", checked: true }),
        "CAF ativo no Pronaf na data de pagamento (não informe o número)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "pagamento_ate_vencimento", checked: true }),
        "Pagamento até o vencimento vigente (sem atraso)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "pessoa_fisica", checked: true }),
        "Pessoa física (PGPAF não se aplica a PJ)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "atividade_nao_agropecuaria" }),
        "Investimento em atividade não agropecuária (vedado)",
      ]),
    ]),
  );

  form.appendChild(
    el("details", { className: "details-block mt-sm", id: "pg-pgpm-details", open: appState.activeMode === "pgpm" }, [
      el("summary", { text: "Comparador PGPM — Preço Mínimo Oficial (opcional)" }),
      el("div", { className: "form-grid mt-xs" }, [
        el("div", { className: "field" }, [
          el("label", { for: "pg-prod-pgpm", text: "Produto PGPM" }),
          prodPgpmSelect,
        ]),
        el("div", { className: "field" }, [
          el("label", { for: "pg-rec-pgpm", text: "Preço recebido (R$/unidade)" }),
          el("input", { id: "pg-rec-pgpm", name: "preco_recebido_pgpm_brl", type: "text", inputmode: "decimal", placeholder: "ex.: 65,00" }),
        ]),
        el("div", { className: "field" }, [
          el("label", { for: "pg-qtd-pgpm", text: "Quantidade (opcional: sacas/kg/t/L)" }),
          el("input", { id: "pg-qtd-pgpm", name: "quantidade_unidades_pgpm", type: "text", inputmode: "decimal", placeholder: "ex.: 100" }),
        ]),
        oesteBaRow,
      ]),
    ]),
  );

  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Simular PGPAF e PGPM" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    try {
      const precoRecPgpaf = String(fd.get("preco_recebido_pgpaf_brl") || "").trim();
      const prodPgpm = String(fd.get("produto_pgpm") || "").trim();
      const precoRecPgpm = String(fd.get("preco_recebido_pgpm_brl") || "").trim();
      const qtdPgpm = String(fd.get("quantidade_unidades_pgpm") || "").trim();

      const res = simularPgpmPgpaf(
        {
          uf: String(fd.get("uf") || defaultUf),
          modalidade: String(fd.get("modalidade") || "custeio"),
          produto_pgpaf: String(fd.get("produto_pgpaf") || "").trim() || null,
          valor_parcela_brl: String(fd.get("valor_parcela_brl") || "0"),
          reducao_proagro_mais_brl: String(fd.get("reducao_proagro_mais_brl") || "0"),
          reducao_bonus_adimplencia_brl: String(fd.get("reducao_bonus_adimplencia_brl") || "0"),
          bonus_ja_utilizado_ano_brl: String(fd.get("bonus_ja_utilizado_ano_brl") || "0"),
          participacao_produto_renda_pct: String(fd.get("participacao_produto_renda_pct") || "100"),
          usar_cesta_investimento: fd.get("usar_cesta_investimento") === "on",
          possui_caf_ativo: fd.get("possui_caf_ativo") === "on",
          pagamento_ate_vencimento: fd.get("pagamento_ate_vencimento") === "on",
          pessoa_fisica: fd.get("pessoa_fisica") === "on",
          linha_pronaf: String(fd.get("linha_pronaf") || "tradicional"),
          atividade_nao_agropecuaria: fd.get("atividade_nao_agropecuaria") === "on",
          preco_recebido_pgpaf_brl: precoRecPgpaf || null,
          produto_pgpm: prodPgpm || null,
          preco_recebido_pgpm_brl: precoRecPgpm || null,
          quantidade_unidades_pgpm: qtdPgpm || null,
          oeste_ba: fd.get("oeste_ba") === "on",
        },
        appState.params,
      );
      const p = res.pgpaf;
      clear(resultBox);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Desconto estimado PGPAF",
            rFormatBrl(p.bonus_estimado_brl),
            p.elegivel
              ? p.limitado_pelo_teto
                ? `Limitado ao teto remanescente (${rFormatBrl(p.teto_anual_remanescente_brl)})`
                : `Bônus aplicado: ${fmtPctBr(p.bonus_pct_aplicado)}%`
              : "Inelegível (ver motivos abaixo)",
            p.elegivel,
          ),
          makeKpi(
            "Base após abatimentos",
            rFormatBrl(p.base_calculo_apos_abatimentos_brl),
            `Parcela ${rFormatBrl(p.valor_parcela_brl)} − Proagro Mais − Adimplência`,
          ),
          makeKpi(
            "Parcela líquida estimada",
            rFormatBrl(p.parcela_liquida_estimada_brl),
            `Teto anual ${p.modalidade}: ${rFormatBrl(p.teto_anual_brl)}`,
          ),
          makeKpi(
            "Bônus na tabela oficial",
            `${fmtPctBr(p.bonus_pct_tabela)}%`,
            `${p.produto_considerado}/${p.uf} (${p.criterio_calculo === "cesta_oficial" ? "cesta oficial" : "produto principal"})`,
          ),
        ]),
      );

      if (p.motivos_inelegibilidade.length > 0) {
        resultBox.appendChild(
          el("div", { className: "alert-box is-error mt-sm" }, [
            el("strong", { text: "Motivos de inelegibilidade ao PGPAF:" }),
            el("ul", { className: "mt-xs" }, p.motivos_inelegibilidade.map((m) => el("li", { text: m }))),
          ]),
        );
      }

      if (p.preco_garantia_brl !== null && p.preco_mercado_brl !== null) {
        const extra = p.preco_recebido_informado_brl !== null
          ? ` · Seu preço: ${rFormatBrl(p.preco_recebido_informado_brl)} (dif. garantia: ${rFormatBrl(p.diferenca_preco_garantia_brl)}, dif. mercado: ${rFormatBrl(p.diferenca_preco_mercado_brl)})`
          : "";
        resultBox.appendChild(
          el("p", {
            className: "small-muted mt-sm",
            text: `Referência ${p.produto_considerado}/${p.uf} (${p.unidade}): preço de garantia ${rFormatBrl(p.preco_garantia_brl)} · preço de mercado ${rFormatBrl(p.preco_mercado_brl)}${extra}.`,
          }),
        );
      }

      if (p.cesta_componentes.length > 0) {
        resultBox.appendChild(
          el("details", { className: "details-block mt-sm", open: true }, [
            el("summary", { text: "Composição da cesta oficial (25,00% cada)" }),
            el(
              "ul",
              { className: "mt-xs" },
              p.cesta_componentes.map((c) =>
                el("li", {
                  text: `${c.componente}: ${c.produto_portaria || "ausente na UF"} — bônus ${fmtPctBr(c.bonus_produto_pct)}% (contribuição +${fmtPctBr(c.contribuicao_pct)}%)`,
                }),
              ),
            ),
            ...(p.cesta_regra_nota
              ? [el("p", { className: "small-muted mt-xs", text: p.cesta_regra_nota })]
              : []),
          ]),
        );
      }

      if (res.pgpm) {
        const g = res.pgpm;
        resultBox.appendChild(
          el("details", { className: "details-block mt-sm", open: true }, [
            el("summary", {
              text: `PGPM — ${g.produto} (${g.regiao}) — ${humanizeSlug("pgpm_status", g.situacao)}`,
            }),
            el("div", { className: "kpi-grid mt-xs" }, [
              makeKpi("Preço mínimo PGPM", rFormatBrl(g.preco_minimo_brl), `${g.unidade} · ${g.portaria}`),
              makeKpi("Preço recebido", rFormatBrl(g.preco_recebido_brl), `Anterior: ${rFormatBrl(g.preco_anterior_brl)}`),
              makeKpi(
                "Diferença unitária",
                rFormatBrl(g.diferenca_unitaria_brl),
                `${fmtPctBr(g.diferenca_pct)}% em relação ao mínimo`,
                !g.abaixo_do_minimo,
              ),
              ...(g.valor_total_diferenca_brl !== null
                ? [
                    makeKpi(
                      `Diferença total (${(() => {
                        const [intPart, fracPart] = String(g.quantidade_unidades).split(".");
                        const intFmt = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
                        return fracPart !== undefined ? `${intFmt},${fracPart}` : intFmt;
                      })()} un.)`,
                      rFormatBrl(g.valor_total_diferenca_brl),
                      `Recebido ${rFormatBrl(g.valor_total_recebido_brl)} vs. mínimo ${rFormatBrl(g.valor_total_minimo_brl)}`,
                    ),
                  ]
                : []),
            ]),
            ...(g.nota ? [el("p", { className: "small-muted mt-xs", text: g.nota })] : []),
            ...(g.instrumentos_conab.length > 0
              ? [
                  el("p", {
                    className: "small-muted mt-xs",
                    text: `Instrumentos CONAB a verificar (sujeito a edital e orçamento federal): ${g.instrumentos_conab.join("; ")}.`,
                  }),
                ]
              : []),
          ]),
        );
      }

      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: p.antecipacao_dias_nota }));
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  let pgMode = appState.activeMode === "pgpm" ? "pgpm" : "pgpaf";
  const btnPgpaf = el("button", {
    type: "button",
    className: "mode-toggle-btn",
    "aria-pressed": pgMode === "pgpaf" ? "true" : "false",
    text: "Bônus PGPAF (PRONAF)",
  });
  const btnPgpm = el("button", {
    type: "button",
    className: "mode-toggle-btn",
    "aria-pressed": pgMode === "pgpm" ? "true" : "false",
    text: "Preço Mínimo PGPM (CONAB)",
  });
  const modeBar = el("div", { className: "mode-toggle", role: "group", "aria-label": "Modo PGPAF ou PGPM" }, [
    btnPgpaf,
    btnPgpm,
  ]);
  const setPgMode = (next) => {
    pgMode = next;
    btnPgpaf.setAttribute("aria-pressed", next === "pgpaf" ? "true" : "false");
    btnPgpm.setAttribute("aria-pressed", next === "pgpm" ? "true" : "false");
    const pgpmDetails = form.querySelector("#pg-pgpm-details");
    if (pgpmDetails) pgpmDetails.open = next === "pgpm";
  };
  btnPgpaf.addEventListener("click", () => setPgMode("pgpaf"));
  btnPgpm.addEventListener("click", () => setPgMode("pgpm"));

  const enhanced = wrapReactivePanel({
    slug: "pgpm-pgpaf",
    title: "PGPAF (Bônus PRONAF) & Preço Mínimo PGPM",
    resultTitle: "Desconto PGPAF e Garantia PGPM",
    badgeText: "Portarias DOU",
    form,
    resultBox,
    sessionBindings: {
      uf: "uf",
    },
    onTriggerCompute: runCompute,
  });
  enhanced.formCol.prepend(modeBar);
  return enhanced.section;
}

function buildPanelContratosAgrarios() {
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "contratos-agrarios-result" });

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "Contratos Agrários: Arrendamento vs. Parceria Rural" }),
      el("span", { className: "badge", text: "Estatuto da Terra · Sem cadastro" }),
    ]),
  );
  form.appendChild(
    el("p", {
      className: "small-muted",
      text: "Informe apenas dados numéricos, datas e categorias anônimas. Não informe nomes das partes, CPF, CNPJ, matrícula, CAR, CCIR nem envie minutas de contrato.",
    }),
  );
  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "ca-tipo", text: "Tipo de contrato avaliado" }),
        el("select", { id: "ca-tipo", name: "tipo_contrato" }, [
          el("option", { value: "parceria", text: "Parceria Rural", selected: true }),
          el("option", { value: "arrendamento", text: "Arrendamento Rural" }),
        ]),
      ]),
      el("div", { className: "field", "data-show-when": "tipo_contrato=parceria" }, [
        el("label", { for: "ca-modalidade", text: "O que o proprietário fornece (teto art. 96, VI)" }),
        el("select", { id: "ca-modalidade", name: "modalidade_parceria" }, [
          el("option", { value: "terra_nua", text: "Terra nua (até 20%)", selected: true }),
          el("option", { value: "terra_preparada", text: "Terra preparada (até 25%)" }),
          el("option", { value: "terra_preparada_moradia", text: "Terra preparada + moradia (até 30%)" }),
          el("option", { value: "conjunto_benfeitorias", text: "Conjunto básico de benfeitorias (até 40%)" }),
          el("option", { value: "maquinas_insumos_cria", text: "Máquinas/insumos ou >50% cria (até 50%)" }),
          el("option", { value: "pecuaria_ultra_extensiva", text: "Pecuária ultra-extensiva (até 75%)" }),
        ]),
      ]),
      el("div", { className: "field", "data-show-when": "tipo_contrato=parceria" }, [
        el("label", { for: "ca-cota", text: "Cota-parte do proprietário (%)" }),
        el("input", { id: "ca-cota", name: "cota_parte_pct", type: "text", value: "20,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-atividade", text: "Atividade (prazo mínimo legal)" }),
        el("select", { id: "ca-atividade", name: "atividade_contrato" }, [
          el("option", { value: "lavoura_temporaria", text: "Lavoura temporária (3 anos)", selected: true }),
          el("option", { value: "pecuaria_pequeno_medio_porte", text: "Pecuária pequeno/médio porte (3 anos)" }),
          el("option", { value: "parceria", text: "Parceria (3 anos)" }),
          el("option", { value: "lavoura_permanente", text: "Lavoura permanente (5 anos)" }),
          el("option", { value: "pecuaria_grande_porte", text: "Pecuária grande porte (5 anos)" }),
          el("option", { value: "exploracao_florestal", text: "Exploração florestal (7 anos)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-inicio", text: "Data de início" }),
        el("input", { id: "ca-inicio", name: "data_inicio", type: "date", value: "2027-01-01", required: true }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-fim", text: "Data de término prevista (opcional)" }),
        el("input", { id: "ca-fim", name: "data_fim_prevista", type: "date" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-valor-cad", text: "Valor cadastral do imóvel (R$, opcional)" }),
        el("input", { id: "ca-valor-cad", name: "valor_imovel_cadastral_brl", type: "text", placeholder: "Ex.: 1000000,00" }),
      ]),
      el("div", { className: "field", "data-show-when": "tipo_contrato=arrendamento" }, [
        el("label", { for: "ca-arr-anual", text: "Preço anual do arrendamento (R$, opcional)" }),
        el("input", { id: "ca-arr-anual", name: "valor_arrendamento_anual_brl", type: "text", placeholder: "Padrão: igual à receita" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-receita", text: "Receita anual do proprietário (R$)" }),
        el("input", { id: "ca-receita", name: "receita_anual_brl", type: "text", value: "120000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-despesas", text: "Despesas proporcionais dedutíveis (R$)" }),
        el("input", { id: "ca-despesas", name: "despesas_anuais_brl", type: "text", value: "30000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-prejuizo", text: "Prejuízo rural acumulado anterior (R$)" }),
        el("input", { id: "ca-prejuizo", name: "prejuizo_acumulado_anterior_brl", type: "text", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ca-outras", text: "Outras rendas tributáveis anuais (R$)" }),
        el("input", { id: "ca-outras", name: "outras_rendas_tributaveis_anuais_brl", type: "text", value: "0,00" }),
      ]),
      el("label", { className: "checkbox-row", "data-show-when": "tipo_contrato=arrendamento" }, [
        el("input", { type: "checkbox", name: "arrendamento_parcial_intensivo" }),
        "Arrendamento parcial intensivo/alta rentabilidade (teto 30%)",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "pagamento_fixo_sem_risco" }),
        "Pagamento fixo em R$ ou sacas/arrobas sem risco produtivo",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "partilha_prejuizo_caso_fortuito", checked: true }),
        "Proprietário compartilha prejuízo em seca/geada/praga",
      ]),
      el("label", { className: "checkbox-row" }, [
        el("input", { type: "checkbox", name: "subordinacao_trabalhista" }),
        "Há subordinação direta, horário fixo ou pessoalidade",
      ]),
    ]),
  );
  form.appendChild(
    el("div", { className: "actions-row" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Analisar Contrato Agrário" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    try {
      const res = analisarContratoAgrario(
        {
          tipo_contrato: String(fd.get("tipo_contrato") || "parceria"),
          modalidade_parceria: String(fd.get("modalidade_parceria") || "terra_nua"),
          cota_parte_pct: String(fd.get("cota_parte_pct") || "20,00"),
          atividade_contrato: String(fd.get("atividade_contrato") || "lavoura_temporaria"),
          data_inicio: String(fd.get("data_inicio") || ""),
          data_fim_prevista: String(fd.get("data_fim_prevista") || "") || null,
          valor_imovel_cadastral_brl: String(fd.get("valor_imovel_cadastral_brl") || "").trim() || null,
          arrendamento_parcial_intensivo: fd.get("arrendamento_parcial_intensivo") === "on",
          valor_arrendamento_anual_brl: String(fd.get("valor_arrendamento_anual_brl") || "").trim() || null,
          receita_anual_brl: String(fd.get("receita_anual_brl") || "0"),
          despesas_anuais_brl: String(fd.get("despesas_anuais_brl") || "0"),
          prejuizo_acumulado_anterior_brl: String(fd.get("prejuizo_acumulado_anterior_brl") || "0"),
          outras_rendas_tributaveis_anuais_brl: String(fd.get("outras_rendas_tributaveis_anuais_brl") || "0"),
          pagamento_fixo_sem_risco: fd.get("pagamento_fixo_sem_risco") === "on",
          partilha_prejuizo_caso_fortuito: fd.get("partilha_prejuizo_caso_fortuito") === "on",
          subordinacao_trabalhista: fd.get("subordinacao_trabalhista") === "on",
          incluir_ics: true,
          versao_normativa: appState.version,
        },
        appState.params,
        appState.version,
      );
      clear(resultBox);
      const tp = res.teto_parceria;
      const ta = res.teto_arrendamento;
      const pr = res.prazo;
      const rs = res.risco_falsa_parceria;
      const cp = res.comparativo_irpf;

      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Teto legal da parceria",
            `${fmtPctBr(tp.teto_legal_pct)}%`,
            tp.excede_teto
              ? `Excedido em ${fmtPctBr(tp.excesso_pp)} p.p. (${tp.alinea_legal})`
              : `Cota informada: ${fmtPctBr(tp.cota_informada_pct)}% (${tp.alinea_legal})`,
            true,
          ),
          makeKpi(
            "Risco de falsa parceria",
            humanizeSlug("contract_risk", rs.nivel_risco),
            `${rs.pontuacao_fatores} fator(es) de atenção`,
          ),
          makeKpi(
            "Notificação de 6 meses",
            formatDateBr(pr.data_limite_notificacao),
            `Término ref.: ${formatDateBr(pr.data_fim_referencia)}`,
          ),
          makeKpi(
            "Economia parceria legítima",
            rFormatBrl(cp.economia_parceria_legitima_brl),
            `Melhor regime: ${
              cp.regime_mais_economico === "parceria_legitima"
                ? "Parceria legítima"
                : cp.regime_mais_economico === "arrendamento"
                  ? "Arrendamento"
                  : "Empate"
            }`,
          ),
        ]),
      );

      if (res.ics_filename && res.ics_content) {
        resultBox.appendChild(
          el("div", { className: "actions-row mt-sm" }, [
            el("button", {
              type: "button",
              className: "btn-primary",
              text: `Baixar lembrete ${res.ics_filename}`,
              onClick: () => downloadIcsOffline(res.ics_filename, res.ics_content),
            }),
          ]),
        );
      }

      const opcaoParceriaLabel =
        cp.parceria_legitima.opcao_mais_vantajosa === "arbitramento_20"
          ? "Arbitramento de 20%"
          : cp.parceria_legitima.opcao_mais_vantajosa === "resultado_real"
            ? "Resultado Real"
            : "Empate";

      const irpfRows = [
        el("tr", {}, [
          el("td", { text: "Arrendamento (aluguel PF)" }),
          el("td", { text: rFormatBrl(cp.valor_arrendamento_anual_brl) }),
          el("td", { text: rFormatBrl(cp.arrendamento_irpf_combinado.imposto_devido_brl) }),
          el("td", { text: `${fmtPctBr(cp.arrendamento_aliquota_efetiva_isolada_pct)}%` }),
          el("td", { text: "Sem dedução rural / sem 20%" }),
        ]),
        el("tr", {}, [
          el("td", { text: "Parceria legítima (atividade rural PF)" }),
          el("td", { text: rFormatBrl(cp.parceria_legitima.receita_produtor_brl) }),
          el("td", { text: rFormatBrl(cp.parceria_melhor_imposto_combinado_brl) }),
          el("td", { text: `${fmtPctBr(cp.parceria_aliquota_efetiva_isolada_pct)}%` }),
          el("td", { text: `Melhor: ${opcaoParceriaLabel}` }),
        ]),
      ];

      resultBox.appendChild(
        el("div", { className: "table-wrap mt-sm" }, [
          el("table", {}, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", { text: "Regime" }),
                el("th", { text: "Receita base" }),
                el("th", { text: "IRPF anual est." }),
                el("th", { text: "Alíq. efetiva isol." }),
                el("th", { text: "Observação" }),
              ]),
            ]),
            el("tbody", {}, irpfRows),
          ]),
        ]),
      );

      resultBox.appendChild(
        el("div", { className: "alerts-stack mt-sm" }, [
          el("strong", { text: "Condição obrigatória para tributação como atividade rural:" }),
          el("p", { text: cp.aviso_condicional_parceria }),
        ]),
      );

      if (ta.teto_anual_brl !== null && ta.valor_imovel_cadastral_brl !== null) {
        resultBox.appendChild(
          el("p", {
            className: "small-muted mt-sm",
            text: `Teto legal do arrendamento (${fmtPctBr(ta.percentual_teto_pct)}% de ${rFormatBrl(ta.valor_imovel_cadastral_brl)}): ${rFormatBrl(ta.teto_anual_brl)}/ano. Valor informado: ${rFormatBrl(ta.valor_arrendamento_anual_brl)} (${ta.excede_teto ? `EXCEDE em ${rFormatBrl(ta.excesso_brl)}` : "dentro do teto"}).`,
          }),
        );
      }

      if (rs.motivos.length > 0) {
        resultBox.appendChild(
          el("div", { className: "alerts-stack mt-sm" }, [
            el("strong", { text: "Fatores de risco de falsa parceria:" }),
            el("ul", {}, rs.motivos.map((m) => el("li", { text: m }))),
          ]),
        );
      }

      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(
        el("p", { className: "small-muted mt-sm", text: res.aviso_legal }),
      );
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "contratos-agrarios",
    title: "Contratos Agrários (Arrendamento × Parceria)",
    resultTitle: "Análise jurídica e tributária",
    badgeText: "Estatuto da Terra",
    form,
    resultBox,
    sessionBindings: {
      receita_bruta_anual: "receita_anual_brl",
    },
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelPfVsPjRural() {
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "pf-vs-pj-rural-result" });

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "Comparador Integrado: PF Rural vs. PJ Rural 2027" }),
      el("span", { className: "badge", text: "LC 224 · CBS/IBS · Sem cadastro" }),
    ]),
  );
  form.appendChild(
    el("p", {
      className: "small-muted",
      text: "Informe apenas valores anuais agregados, percentuais e quantidade de sócios. Não informe CPF, CNPJ, razão social, matrícula nem envie balancetes identificados.",
    }),
  );

  form.appendChild(
    el("div", { className: "form-grid" }, [
      el("div", { className: "field" }, [
        el("label", { for: "pvp-receita", text: "Receita bruta anual (R$)" }),
        el("input", { id: "pvp-receita", name: "receita_bruta_anual_brl", type: "text", value: "6000000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", {
          for: "pvp-despesas",
          text: "Despesas dedutíveis anuais (R$, sem folha, pró-labore, FUNRURAL/SENAR nem tributos sobre consumo)",
        }),
        el("input", { id: "pvp-despesas", name: "despesas_dedutiveis_anual_brl", type: "text", value: "4200000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-folha", text: "Folha salarial anual de empregados (R$)" }),
        el("input", { id: "pvp-folha", name: "folha_salarial_anual_brl", type: "text", value: "300000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-insumos", text: "Insumos creditáveis anuais (R$)" }),
        el("input", { id: "pvp-insumos", name: "insumos_creditaveis_anual_brl", type: "text", value: "2500000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-socios", text: "Número de sócios (partes iguais)" }),
        el("input", { id: "pvp-socios", name: "num_socios", type: "number", min: "1", max: "50", step: "1", value: "2" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-prolabore", text: "Pró-labore mensal por sócio (R$)" }),
        el("input", { id: "pvp-prolabore", name: "pro_labore_mensal_por_socio_brl", type: "text", value: "5000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-outras", text: "Outras rendas tributáveis anuais PF (R$)" }),
        el("input", { id: "pvp-outras", name: "outras_rendas_pf_anuais_brl", type: "text", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-prejuizo", text: "Prejuízo rural acumulado anterior (R$)" }),
        el("input", { id: "pvp-prejuizo", name: "prejuizo_acumulado_anterior_brl", type: "text", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-regime-prod", text: "Regime predominante da produção (IBS/CBS 2027)" }),
        el("select", { id: "pvp-regime-prod", name: "regime_produto_reforma" }, [
          el("option", { value: "redutor_60", text: "Redutor agro 60% (Anexo IX)", selected: true }),
          el("option", { value: "cesta_basica_zero", text: "Cesta Básica (alíquota zero)" }),
          el("option", { value: "aliquota_padrao", text: "Alíquota padrão" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-aliq-ins", text: "Alíquota média de IBS/CBS nos insumos (%, opcional)" }),
        el("input", { id: "pvp-aliq-ins", name: "aliquota_media_insumos_pct", type: "text", placeholder: "Usar alíquota padrão oficial" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pvp-versao", text: "Cenário / ano de referência" }),
        el("select", { id: "pvp-versao", name: "versao_normativa" }, [
          el("option", { value: "2027-01", text: "2027 (CBS/IBS — projeção provisória)", selected: true }),
          el("option", { value: "2026-12", text: "2026 (PIS/COFINS — regras vigentes)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("span", { className: "field-caption small-muted", text: "PIS/COFINS (apenas cenário 2026)" }),
        el("label", { className: "checkbox-row", for: "pvp-zero-pis" }, [
          el("input", { id: "pvp-zero-pis", name: "aliquota_zero_pis_cofins", type: "checkbox", disabled: true }),
          el("span", { text: "Receita com alíquota zero / exportação" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("span", { className: "field-caption small-muted", text: "Dividendos (Lei 15.270/2025)" }),
        el("label", { className: "checkbox-row", for: "pvp-distribuir" }, [
          el("input", { id: "pvp-distribuir", name: "distribuir_lucros_mensalmente", type: "checkbox", checked: true }),
          el("span", { text: "Distribuir lucro mensalmente aos sócios" }),
        ]),
      ]),
    ]),
  );

  const versaoSel = form.querySelector("#pvp-versao");
  const zeroPisChk = form.querySelector("#pvp-zero-pis");
  const syncPisState = () => {
    if (!versaoSel || !zeroPisChk) return;
    const is2026 = versaoSel.value === "2026-12";
    zeroPisChk.disabled = !is2026;
    if (!is2026) zeroPisChk.checked = false;
  };
  if (versaoSel) {
    versaoSel.addEventListener("change", syncPisState);
    syncPisState();
  }

  form.appendChild(
    el("div", { className: "actions-row mt-sm" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Comparar PF vs. PJ Rural" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const val = (k) => String(fd.get(k) ?? "").trim();
      const input = {
        receita_bruta_anual_brl: val("receita_bruta_anual_brl"),
        despesas_dedutiveis_anual_brl: val("despesas_dedutiveis_anual_brl") || "0",
        folha_salarial_anual_brl: val("folha_salarial_anual_brl") || "0",
        insumos_creditaveis_anual_brl: val("insumos_creditaveis_anual_brl") || "0",
        num_socios: val("num_socios") || "1",
        pro_labore_mensal_por_socio_brl: val("pro_labore_mensal_por_socio_brl") || "0",
        outras_rendas_pf_anuais_brl: val("outras_rendas_pf_anuais_brl") || "0",
        prejuizo_acumulado_anterior_brl: val("prejuizo_acumulado_anterior_brl") || "0",
        regime_produto_reforma: val("regime_produto_reforma") || "redutor_60",
        aliquota_media_insumos_pct: val("aliquota_media_insumos_pct") || null,
        aliquota_zero_pis_cofins:
          val("versao_normativa") === "2026-12" && fd.get("aliquota_zero_pis_cofins") !== null,
        distribuir_lucros_mensalmente: fd.get("distribuir_lucros_mensalmente") !== null,
        versao_normativa: val("versao_normativa") || "2027-01",
      };
      const res = compararPfVsPjRural(input, appState.params, input.versao_normativa);
      const pf = res.cenario_pf;
      const lp = res.cenario_pj_lucro_presumido;
      const lr = res.cenario_pj_lucro_real;
      const pl = res.pro_labore_inss;
      const pe = res.ponto_equilibrio_lp_lr;

      const vencedor = res.ranking[0];
      resultBox.appendChild(
        el("div", { className: "kpi-grid mt-md" }, [
          makeKpi(
            "Regime mais econômico",
            vencedor.nome,
            `Parâmetros ${res.versao_parametros}${res.provisional ? " [PROVISÓRIO]" : ""}`,
            true,
          ),
          makeKpi(
            "Carga total do vencedor",
            rFormatBrl(vencedor.carga_total_brl),
            `${fmtPctBr(vencedor.aliquota_efetiva_pct)}% sobre a receita bruta`,
          ),
          makeKpi(
            "Economia anual estimada",
            rFormatBrl(res.economia_vs_segundo_brl),
            `vs. 2º colocado | ${rFormatBrl(res.economia_vs_pf_brl)} vs. PF`,
          ),
          makeKpi(
            "Equilíbrio Presumido vs. Real",
            pe.margem_equilibrio_aproximada_pct !== null
              ? `${fmtPctBr(pe.margem_equilibrio_aproximada_pct)}%`
              : "N/A",
            `Margem atual: ${fmtPctBr(pe.margem_operacional_atual_pct)}%`,
          ),
        ]),
      );
      if (input.aliquota_zero_pis_cofins || input.regime_produto_reforma === "aliquota_zero") {
        resultBox.appendChild(
          el("div", { className: "alert-box info mt-sm no-print" }, [
            el("strong", { text: "Operação de exportação / alíquota zero: " }),
            el("span", {
              text: "Se você exporta produção agroalimentar (Exporta Fácil ou DU-E), simule IOF 0%, imunidades, Drawback e 5 regimes no ",
            }),
            el("a", {
              href: "https://vstiago.github.io/mei-br/exportacao-produtos/",
              text: "Simulador de Exportação de Produtos (mei-br) →",
            }),
          ]),
        );
      }

      const tbl = el("table", { className: "data-table mt-sm" }, [
        el("thead", {}, [
          el("tr", {}, [
            el("th", { text: "Pos." }),
            el("th", { text: "Regime" }),
            el("th", { text: "Carga total anual" }),
            el("th", { text: "Alíq. efetiva" }),
            el("th", { text: "Lucro líquido est." }),
            el("th", { text: "Dif. vs. vencedor" }),
          ]),
        ]),
        el(
          "tbody",
          {},
          res.ranking.map((row) =>
            el("tr", {}, [
              el("td", { text: `${row.posicao}º` }),
              el("td", { text: row.nome }),
              el("td", { text: rFormatBrl(row.carga_total_brl) }),
              el("td", { text: `${fmtPctBr(row.aliquota_efetiva_pct)}%` }),
              el("td", { text: rFormatBrl(row.lucro_liquido_estimado_brl) }),
              el("td", { text: rFormatBrl(row.diferenca_vs_vencedor_brl) }),
            ]),
          ),
        ),
      ]);
      resultBox.appendChild(el("div", { className: "table-wrap mt-sm" }, [tbl]));

      const detailTbl = el("table", { className: "data-table mt-sm" }, [
        el("thead", {}, [
          el("tr", {}, [
            el("th", { text: "Componente" }),
            el("th", { text: "PF Rural" }),
            el("th", { text: "PJ Lucro Presumido" }),
            el("th", { text: "PJ Lucro Real" }),
          ]),
        ]),
        el("tbody", {}, [
          el("tr", {}, [
            el("td", { text: "IRPF / IRPJ + Adicional" }),
            el("td", { text: rFormatBrl(pf.irpf_rural_melhor_brl) }),
            el("td", { text: rFormatBrl(lp.irpj_total_brl) }),
            el("td", { text: rFormatBrl(lr.irpj_total_brl) }),
          ]),
          el("tr", {}, [
            el("td", { text: "CSLL" }),
            el("td", { text: "R$ 0,00" }),
            el("td", { text: rFormatBrl(lp.csll_brl) }),
            el("td", { text: rFormatBrl(lr.csll_brl) }),
          ]),
          el("tr", {}, [
            el("td", { text: "FUNRURAL (melhor opção)" }),
            el("td", { text: `${rFormatBrl(pf.funrural_melhor_brl)} (${humanizeSlug("funrural", pf.opcao_funrural)})` }),
            el("td", { text: `${rFormatBrl(lp.funrural_melhor_brl)} (${humanizeSlug("funrural", lp.opcao_funrural)})` }),
            el("td", { text: `${rFormatBrl(lr.funrural_melhor_brl)} (${humanizeSlug("funrural", lr.opcao_funrural)})` }),
          ]),
          el("tr", {}, [
            el("td", { text: "Consumo (IBS/CBS ou PIS/COFINS)" }),
            el("td", { text: rFormatBrl(pf.ibs_cbs_pf_brl) }),
            el("td", { text: rFormatBrl(lp.consumo_brl) }),
            el("td", { text: rFormatBrl(lr.consumo_brl) }),
          ]),
          el("tr", {}, [
            el("td", { text: "INSS patronal pró-labore (20%)" }),
            el("td", { text: "R$ 0,00" }),
            el("td", { text: rFormatBrl(lp.inss_patronal_pro_labore_brl) }),
            el("td", { text: rFormatBrl(lr.inss_patronal_pro_labore_brl) }),
          ]),
          el("tr", {}, [
            el("td", { text: "INSS individual sócios (11% até teto)" }),
            el("td", { text: "R$ 0,00" }),
            el("td", { text: rFormatBrl(lp.inss_socios_individual_brl) }),
            el("td", { text: rFormatBrl(lr.inss_socios_individual_brl) }),
          ]),
          el("tr", {}, [
            el("td", { text: "IRRF Dividendos (10% se > R$ 50k/mês)" }),
            el("td", { text: "R$ 0,00" }),
            el("td", { text: rFormatBrl(lp.dividendos.irrf_anual_total_brl) }),
            el("td", { text: rFormatBrl(lr.dividendos.irrf_anual_total_brl) }),
          ]),
        ]),
      ]);
      resultBox.appendChild(el("div", { className: "table-wrap mt-sm" }, [detailTbl]));

      resultBox.appendChild(
        el("p", {
          className: "small-muted mt-sm",
          text: `Pró-labore (${pl.num_socios} sócio(s), ${rFormatBrl(pl.pro_labore_mensal_por_socio_brl)}/mês cada): ${humanizeErrorFields(pl.regra_sem_dupla_contagem)}`,
        }),
      );
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: humanizeErrorFields(pe.nota) }));

      resultBox.appendChild(
        el("div", { className: "alerts-stack mt-sm" }, [
          el("strong", { text: "Custos não tributários omitidos nesta estimativa:" }),
          el("ul", {}, res.custos_omitidos.map((item) => el("li", { text: item }))),
        ]),
      );

      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const citEl = makeCitationsBlock(res.citacoes);
      if (citEl) resultBox.appendChild(citEl);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "pf-vs-pj-rural",
    title: "Comparador PF vs. PJ Rural 2027",
    subtitle: "PF Rural × Lucro Presumido × Lucro Real com pró-labore e IBS/CBS",
    enableShareCard: true,
    resultTitle: "Ranking dos 3 regimes",
    badgeText: "LC 224 · CBS/IBS",
    form,
    resultBox,
    sessionBindings: {
      receita_bruta_anual: "receita_bruta_anual_brl",
      folha_salarial_anual: "folha_salarial_anual_brl",
    },
    onTriggerCompute: runCompute,
    onAfterHydrate: syncPisState,
  }).section;
}

function buildPanelRenegociacaoCredito() {
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "renegociacao-credito-result" });
  let localMuni = appState.selectedMuni;

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "Renegociação & Alongamento de Crédito Rural (MCR 2-6-4 / Súmula 298 STJ)" }),
      el("span", { className: "badge", text: "S2iD/DOU · Sem cadastro" }),
    ]),
  );
  form.appendChild(
    el("p", {
      className: "small-muted",
      text: "Avalie requisitos legais de prorrogação, histórico climático municipal e simule novo cronograma SAC ou Price. Não informe CPF, CNPJ, nome, agência/conta nem número da cédula rural.",
    }),
  );

  let reactiveCtrl = null;
  const picker = makeMuniPicker("rc", localMuni, (m) => {
    localMuni = m;
    appState.selectedMuni = m;
    if (reactiveCtrl) reactiveCtrl.trigger();
  });
  form.appendChild(el("div", { className: "form-grid" }, [picker]));

  form.appendChild(
    el("div", { className: "form-grid mt-sm" }, [
      el("div", { className: "field" }, [
        el("label", { for: "rc-saldo", text: "Saldo devedor total (R$)" }),
        el("input", { id: "rc-saldo", name: "saldo_devedor_brl", type: "text", value: "200000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-parcela", text: "Valor da parcela vencendo (R$, opcional)" }),
        el("input", { id: "rc-parcela", name: "valor_parcela_vencendo_brl", type: "text", value: "50000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-taxa", text: "Taxa efetiva contratual (% a.a.)" }),
        el("input", { id: "rc-taxa", name: "taxa_contratual_anual_pct", type: "text", value: "8,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-prazo", text: "Novo prazo total (anos)" }),
        el("input", { id: "rc-prazo", name: "prazo_anos", type: "number", min: "1", max: "30", step: "1", value: "5" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-carencia", text: "Carência (anos)" }),
        el("input", { id: "rc-carencia", name: "carencia_anos", type: "number", min: "0", max: "10", step: "1", value: "1" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-sistema", text: "Sistema de amortização" }),
        el("select", { id: "rc-sistema", name: "sistema_amortizacao" }, [
          el("option", { value: "sac", text: "SAC (amortização constante)" }),
          el("option", { value: "price", text: "Price (parcela fixa)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-juros-carencia", text: "Juros na carência" }),
        el("select", { id: "rc-juros-carencia", name: "juros_na_carencia" }, [
          el("option", { value: "pagar", text: "Pagar mensalmente" }),
          el("option", { value: "capitalizar", text: "Capitalizar no saldo" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-venc", text: "Vencimento da parcela (opcional)" }),
        el("input", { id: "rc-venc", name: "data_vencimento_parcela", type: "date" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-prot", text: "Protocolo previsto (opcional)" }),
        el("input", { id: "rc-prot", name: "data_protocolo_previsto", type: "date" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-inad", text: "Mora ilustrativa (% a.a., opcional)" }),
        el("input", { id: "rc-inad", name: "taxa_inadimplencia_anual_pct", type: "text", placeholder: "12,00 (padrão)" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-multa", text: "Multa de atraso (%, opcional)" }),
        el("input", { id: "rc-multa", name: "multa_atraso_pct", type: "text", placeholder: "2,00 (padrão)" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rc-versao", text: "Base normativa" }),
        el("select", { id: "rc-versao", name: "versao_parametros" }, [
          el("option", { value: "2027-01", text: "2027-01 (atual)", selected: appState.version === "2027-01" }),
          el("option", { value: "2026-12", text: "2026-12", selected: appState.version === "2026-12" }),
        ]),
      ]),
    ]),
  );

  const mkCheck = (id, name, label, checked = false) =>
    el("label", { className: "checkbox-row", for: id }, [
      el("input", { id, name, type: "checkbox", checked }),
      el("span", { text: label }),
    ]);

  form.appendChild(
    el("div", { className: "mt-sm" }, [
      el("strong", { text: "Hipóteses legais do MCR 2-6-4 (basta marcar ao menos 1):" }),
      mkCheck("rc-hip-com", "dificuldade_comercializacao", "Dificuldade temporária de comercialização dos produtos"),
      mkCheck("rc-hip-safra", "frustracao_safra", "Frustração de safra por fatores adversos", true),
      mkCheck("rc-hip-ocorr", "ocorrencia_prejudicial", "Ocorrência prejudicial ao desenvolvimento da exploração"),
    ]),
  );

  form.appendChild(
    el("div", { className: "mt-sm" }, [
      el("strong", { text: "Requisitos complementares:" }),
      mkCheck("rc-cap", "capacidade_pagamento_futura", "Capacidade de pagamento futura demonstrada (fluxo de caixa projetado)", true),
      mkCheck("rc-prot-flag", "protocolo_antes_vencimento", "Protocolo administrativo formal antes do vencimento (quando não informar ambas as datas)", true),
      mkCheck("rc-proagro", "vinculado_zarc_proagro", "Operação de custeio vinculada a ZARC / PROAGRO (Res. CMN nº 5.315/2026)"),
    ]),
  );

  form.appendChild(
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn-primary", text: "Avaliar alongamento e simular" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) {
      showPiiError(resultBox, piiErr);
      return;
    }
    const fd = new FormData(form);
    const codeRaw = String(fd.get("code_muni") || "").trim();
    const muni = localMuni || (codeRaw && appState.munis?.byCode.get(Number(codeRaw)));
    if (!muni) {
      showFormError(resultBox, new Error("Selecione um município IBGE válido na lista acima."));
      return;
    }
    const vParcela = String(fd.get("valor_parcela_vencendo_brl") || "").trim();
    const vInad = String(fd.get("taxa_inadimplencia_anual_pct") || "").trim();
    const vMulta = String(fd.get("multa_atraso_pct") || "").trim();
    const vVenc = String(fd.get("data_vencimento_parcela") || "").trim();
    const vProt = String(fd.get("data_protocolo_previsto") || "").trim();
    try {
      const res = avaliarRenegociacaoCredito(
        {
          code_muni: muni.code_muni,
          saldo_devedor_brl: String(fd.get("saldo_devedor_brl") || "0").trim(),
          valor_parcela_vencendo_brl: vParcela || null,
          taxa_contratual_anual_pct: String(fd.get("taxa_contratual_anual_pct") || "0").trim(),
          prazo_anos: Number(fd.get("prazo_anos") || 5),
          carencia_anos: Number(fd.get("carencia_anos") || 0),
          sistema_amortizacao: String(fd.get("sistema_amortizacao") || "sac"),
          juros_na_carencia: String(fd.get("juros_na_carencia") || "pagar"),
          dificuldade_comercializacao: form.querySelector("#rc-hip-com").checked,
          frustracao_safra: form.querySelector("#rc-hip-safra").checked,
          ocorrencia_prejudicial: form.querySelector("#rc-hip-ocorr").checked,
          capacidade_pagamento_futura: form.querySelector("#rc-cap").checked,
          data_vencimento_parcela: vVenc || null,
          data_protocolo_previsto: vProt || null,
          protocolo_antes_vencimento: form.querySelector("#rc-prot-flag").checked,
          taxa_inadimplencia_anual_pct: vInad || null,
          multa_atraso_pct: vMulta || null,
          vinculado_zarc_proagro: form.querySelector("#rc-proagro").checked,
        },
        muni,
        appState.params,
        String(fd.get("versao_parametros") || appState.version),
      );

      clear(resultBox);
      const statusLabel = {
        elegivel_com_requisitos: "Elegível com requisitos preenchidos",
        elegivel_com_ressalvas: "Elegível com ressalvas / pendências",
        nao_enquadrado: "Não enquadrado no MCR 2-6-4",
      }[res.status_enquadramento];
      const sim = res.simulacao_alongada;
      const comp = res.comparativo_inadimplencia;
      const ctx = res.contexto_climatico;

      const card = el("div", { className: "panel mt-md" });
      card.appendChild(
        el("div", { className: "panel-header" }, [
          el("h3", { text: `${res.municipio_nome}/${res.municipio_uf} — ${statusLabel}` }),
          el("span", {
            className: res.status_enquadramento === "elegivel_com_requisitos" ? "badge" : "badge badge-warn",
            text: `Hipóteses: ${res.hipoteses_atendidas_count}/3`,
          }),
        ]),
      );

      card.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "1ª prestação (amort.)",
            rFormatBrl(sim.primeira_prestacao_amortizacao_brl),
            `${sim.sistema_amortizacao.toUpperCase()} · ${sim.prazo_total_meses}m (carência ${sim.carencia_meses}m)`,
            true,
          ),
          makeKpi(
            "Juros totais no alongamento",
            rFormatBrl(sim.total_juros_brl),
            `Taxa ${fmtPctBr(sim.taxa_efetiva_anual_pct)}% a.a.`,
          ),
          makeKpi(
            "Total inadimplência (12m ilus.)",
            rFormatBrl(comp.encargos_inadimplencia_12m_total_brl),
            `Mora ${fmtPctBr(comp.taxa_inadimplencia_anual_pct)}% + multa ${fmtPctBr(comp.multa_atraso_pct)}%`,
          ),
          makeKpi(
            "Diferença estimada (12m)",
            rFormatBrl(comp.economia_estimada_12m_brl),
            `Contratual 12m: ${rFormatBrl(comp.juros_contratuais_12m_brl)}`,
          ),
        ]),
      );

      card.appendChild(el("div", { className: "alert-box is-info mt-sm", text: res.resumo_sumula_298 }));
      card.appendChild(el("div", { className: "alert-box is-info mt-sm", text: `Contexto climático S2iD/DOU: ${ctx.resumo_contexto}` }));
      card.appendChild(el("div", { className: "alert-box is-warn mt-sm", text: res.nota_extraordinaria_2026.resumo }));

      card.appendChild(el("h4", { className: "mt-md", text: "Checklist documental (protocolar ANTES do vencimento)" }));
      card.appendChild(
        el(
          "ul",
          {},
          res.checklist_documental.map((item) => el("li", { text: item })),
        ),
      );

      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) card.appendChild(alertsEl);

      card.appendChild(el("p", { className: "small-muted mt-sm", text: comp.nota_cenario_ilustrativo }));
      card.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));

      const cits = makeCitationsBlock(res.citacoes);
      if (cits) card.appendChild(cits);

      resultBox.appendChild(card);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "renegociacao-credito",
    title: "Renegociação de Crédito Rural (MCR 2-6-4)",
    resultTitle: "Alongamento e Súmula 298 STJ",
    badgeText: "MCR 2-6-4",
    form,
    resultBox,
    onTriggerCompute: runCompute,
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelRomaneioGraos() {
  const form = el("form", { className: "panel" });
  const resultBox = el("div", { id: "romaneio-graos-result" });

  form.appendChild(
    el("div", { className: "panel-header" }, [
      el("h3", { text: "Conferência de Romaneio & Desconto de Grãos" }),
      el("span", { className: "badge", text: "Offline · Fila da balança" }),
    ]),
  );
  form.appendChild(
    el("p", {
      className: "small-muted",
      text: "Confira rapidamente os descontos de umidade, impureza, avariados e quebra técnica direto no celular. Não informe placa, motorista, nome de fazenda, CNPJ do armazém, número do romaneio ou chave de nota fiscal.",
    }),
  );

  form.appendChild(
    el("div", { className: "form-grid mt-sm" }, [
      el("div", { className: "field" }, [
        el("label", { for: "rg-cultura", text: "Cultura" }),
        el("select", { id: "rg-cultura", name: "cultura" }, [
          el("option", { value: "soja", text: "Soja (IN MAPA nº 11/2007)" }),
          el("option", { value: "milho", text: "Milho (IN MAPA nº 60/2011)" }),
          el("option", { value: "arroz", text: "Arroz em casca (IN MAPA nº 6/2009)" }),
          el("option", { value: "feijao", text: "Feijão comum (IN MAPA nº 12/2008)" }),
          el("option", { value: "trigo", text: "Trigo (IN MAPA nº 38/2010)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-bruto", text: "Peso bruto (kg)" }),
        el("input", { id: "rg-bruto", name: "peso_bruto_kg", type: "text", inputmode: "decimal", value: "42000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-tara", text: "Tara do veículo (kg)" }),
        el("input", { id: "rg-tara", name: "tara_kg", type: "text", inputmode: "decimal", value: "12000,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-umidade", text: "Umidade apurada (%)" }),
        el("input", { id: "rg-umidade", name: "umidade_pct", type: "text", inputmode: "decimal", value: "18,50" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-impureza", text: "Impureza (%)" }),
        el("input", { id: "rg-impureza", name: "impureza_pct", type: "text", inputmode: "decimal", value: "2,20" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-avariados", text: "Avariados (%)" }),
        el("input", { id: "rg-avariados", name: "avariados_pct", type: "text", inputmode: "decimal", value: "9,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-preco", text: "Preço da saca 60 kg (R$, opcional)" }),
        el("input", { id: "rg-preco", name: "preco_saca_brl", type: "text", inputmode: "decimal", value: "130,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-romaneio", text: "Peso líquido no romaneio (kg, opcional)" }),
        el("input", { id: "rg-romaneio", name: "peso_liquido_romaneio_kg", type: "text", inputmode: "decimal", placeholder: "Ex.: 27650,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-modo", text: "Modo de desconto" }),
        el("select", { id: "rg-modo", name: "modo_desconto" }, [
          el("option", { value: "cascata", text: "Cascata (físico oficial, padrão)" }),
          el("option", { value: "linear", text: "Linear (soma simples educativa)" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-ordem", text: "Ordem na tabela" }),
        el("select", { id: "rg-ordem", name: "ordem_aplicacao" }, [
          el("option", { value: "umidade_impureza_avariados", text: "Umidade → Impureza → Avariados" }),
          el("option", { value: "impureza_umidade_avariados", text: "Impureza → Umidade → Avariados" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-meses", text: "Meses armazenados (quebra técnica)" }),
        el("input", { id: "rg-meses", name: "meses_armazenagem", type: "number", min: "0", max: "60", step: "1", value: "0" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-qt", text: "Quebra técnica mensal (%, opcional)" }),
        el("input", { id: "rg-qt", name: "quebra_tecnica_mensal_pct", type: "text", inputmode: "decimal", placeholder: "0,30 (padrão)" }),
      ]),
    ]),
  );

  const advDetails = el("details", { className: "mt-sm" }, [
    el("summary", { text: "Ajustes contratuais e alertas de classificação (opcional)" }),
    el("div", { className: "form-grid mt-sm" }, [
      el("div", { className: "field" }, [
        el("label", { for: "rg-ubase", text: "Umidade base contratual (%, opcional)" }),
        el("input", { id: "rg-ubase", name: "umidade_base_pct", type: "text", inputmode: "decimal", placeholder: "Padrão MAPA" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-ibase", text: "Impureza base contratual (%, opcional)" }),
        el("input", { id: "rg-ibase", name: "impureza_base_pct", type: "text", inputmode: "decimal", placeholder: "Padrão MAPA" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-abase", text: "Avariados base contratual (%, opcional)" }),
        el("input", { id: "rg-abase", name: "avariados_base_pct", type: "text", inputmode: "decimal", placeholder: "Padrão MAPA" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-ardidos", text: "Ardidos/queimados (%, só alerta)" }),
        el("input", { id: "rg-ardidos", name: "ardidos_pct", type: "text", inputmode: "decimal", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-esverdeados", text: "Esverdeados (%, só alerta)" }),
        el("input", { id: "rg-esverdeados", name: "esverdeados_pct", type: "text", inputmode: "decimal", value: "0,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "rg-quebrados", text: "Quebrados/partidos (%, só alerta)" }),
        el("input", { id: "rg-quebrados", name: "quebrados_pct", type: "text", inputmode: "decimal", value: "0,00" }),
      ]),
    ]),
  ]);
  form.appendChild(advDetails);

  form.appendChild(
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Conferir romaneio" }),
    ]),
  );

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    const fd = new FormData(form);
    const optStr = (k) => {
      const v = String(fd.get(k) || "").trim();
      return v || null;
    };
    const mesesRaw = Number(fd.get("meses_armazenagem") || 0);
    try {
      const res = conferirRomaneioGraos(
        {
          cultura: String(fd.get("cultura") || "soja"),
          peso_bruto_kg: String(fd.get("peso_bruto_kg") || "").trim(),
          tara_kg: String(fd.get("tara_kg") || "0").trim(),
          umidade_pct: String(fd.get("umidade_pct") || "").trim(),
          impureza_pct: String(fd.get("impureza_pct") || "0").trim(),
          avariados_pct: String(fd.get("avariados_pct") || "0").trim(),
          ardidos_pct: String(fd.get("ardidos_pct") || "0").trim(),
          esverdeados_pct: String(fd.get("esverdeados_pct") || "0").trim(),
          quebrados_pct: String(fd.get("quebrados_pct") || "0").trim(),
          modo_desconto: String(fd.get("modo_desconto") || "cascata"),
          ordem_aplicacao: String(fd.get("ordem_aplicacao") || "umidade_impureza_avariados"),
          umidade_base_pct: optStr("umidade_base_pct"),
          impureza_base_pct: optStr("impureza_base_pct"),
          avariados_base_pct: optStr("avariados_base_pct"),
          quebra_tecnica_mensal_pct: optStr("quebra_tecnica_mensal_pct"),
          meses_armazenagem: mesesRaw,
          preco_saca_brl: optStr("preco_saca_brl"),
          peso_liquido_romaneio_kg: optStr("peso_liquido_romaneio_kg"),
          competencia: appState.version === "2026-12" || appState.version === "2027-01" ? appState.version : null,
        },
        appState.params,
        appState.version,
      );

      clear(resultBox);
      const statusBadgeMap = {
        compativel: { label: "Romaneio compatível", cls: "badge" },
        desconto_maior_no_romaneio: { label: "Desconto maior no romaneio", cls: "badge badge-warn" },
        desconto_menor_no_romaneio: { label: "Desconto menor no romaneio", cls: "badge" },
        nao_informado: { label: res.enquadramento_mapa.norma, cls: "badge" },
      };
      const st = statusBadgeMap[res.conferencia.status_conferencia];

      resultBox.appendChild(
        el("div", { className: "panel-header" }, [
          el("h3", { text: `${res.enquadramento_mapa.cultura_nome}` }),
          el("span", { className: st.cls, text: st.label }),
        ]),
      );

      const kpis = [
        makeKpi(
          "Peso líquido calculado",
          `${formatDecBr(res.peso_liquido_kg, 2)} kg`,
          `${formatDecBr(res.sacas_liquidas, 4)} sc de 60 kg`,
          true,
        ),
        makeKpi(
          "Desconto total",
          `${formatDecBr(res.desconto_total_kg, 2)} kg`,
          `${fmtPctBr(res.desconto_total_pct)}% · ${formatDecBr(res.sacas_descontadas, 4)} sc`,
        ),
        makeKpi(
          "Peso da carga",
          `${formatDecBr(res.peso_carga_kg, 2)} kg`,
          `${formatDecBr(res.sacas_carga, 4)} sc (bruto − tara)`,
        ),
      ];
      if (res.valor_liquido_brl !== null) {
        kpis.push(
          makeKpi(
            "Valor líquido estimado",
            rFormatBrl(res.valor_liquido_brl),
            `Desconto: ${rFormatBrl(res.valor_descontado_brl)}`,
          ),
        );
      }
      resultBox.appendChild(el("div", { className: "kpi-grid" }, kpis));

      if (res.conferencia.status_conferencia !== "nao_informado") {
        const cls =
          res.conferencia.status_conferencia === "desconto_maior_no_romaneio"
            ? "alert-box is-warn mt-sm"
            : "alert-box is-info mt-sm";
        const extraBrl =
          res.conferencia.divergencia_brl !== null
            ? ` (diferença financeira: ${rFormatBrl(res.conferencia.divergencia_brl)})`
            : "";
        resultBox.appendChild(el("div", { className: cls, text: `${res.conferencia.resumo}${extraBrl}` }));
      }

      const comp = res.comparativo_cascata_linear;
      const diffBrlTxt =
        comp.diferenca_cascata_vs_linear_brl !== null
          ? ` · ${rFormatBrl(comp.diferenca_cascata_vs_linear_brl)}`
          : "";
      resultBox.appendChild(
        el("div", {
          className: "alert-box is-info mt-sm",
          text: `Comparativo Cascata vs. Linear: cascata preserva ${formatDecBr(comp.diferenca_cascata_vs_linear_kg, 2)} kg (${formatDecBr(comp.diferenca_cascata_vs_linear_sacas, 4)} sc${diffBrlTxt}) a mais do que a soma linear simples.`,
        }),
      );

      resultBox.appendChild(el("h4", { className: "mt-md", text: "Passo a passo dos descontos" }));
      resultBox.appendChild(
        createResponsiveTable(
          document,
          ["Etapa", "Antes (kg)", "Taxa (%)", "Desconto (kg)", "Depois (kg)"],
          res.etapas.map((et) => [
            et.etapa,
            formatDecBr(et.peso_antes_kg, 2),
            `${fmtPctBr(et.taxa_pct_precisa)}%`,
            `−${formatDecBr(et.desconto_kg, 2)}`,
            formatDecBr(et.peso_depois_kg, 2),
          ]),
        ),
      );

      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.enquadramento_mapa.observacao }));
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "romaneio-graos",
    title: "Romaneio & Desconto de Grãos",
    subtitle: "Descontos em cascata (IN MAPA) e quebra técnica direto da balança",
    enableShareCard: true,
    resultTitle: "Peso líquido e descontos",
    badgeText: "Offline · Balança",
    debounceMs: 250,
    form,
    resultBox,
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelPecuaria() {
  let reactiveCtrl = null;
  const resultBox = el("div", { id: "pecuaria-result", className: "result-area", "aria-live": "polite" });
  const muniPicker = makeMuniPicker("pec", appState.selectedMuni, () => {
    if (reactiveCtrl) reactiveCtrl.trigger();
  });

  const makeIntField = (id, name, label, defaultVal = "0") =>
    el("div", { className: "field" }, [
      el("label", { for: id, text: label }),
      el("input", {
        id,
        name,
        type: "number",
        min: "0",
        max: "5000000",
        step: "1",
        inputmode: "numeric",
        value: defaultVal,
      }),
    ]);

  const form = el("form", { className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Pecuária — Lotação de Pastagem (UA/ha) & ITR" }),
        el("p", {
          text: "Compare manejo de pastagem (UA Embrapa = 450 kg PV) com cabeças ajustadas do ITR (IN SRF nº 256/2002) e verifique a dispensa regional (1.000 / 500 / 200 ha). Não informe SISBOV, brinco, GTA ou inscrição estadual.",
        }),
      ]),
      el("span", { className: "badge", text: "IN SRF nº 256/2002" }),
    ]),
    el("h3", { className: "mt-md", text: "1. Imóvel e Área de Pastagem" }),
    el("div", { className: "form-grid" }, [
      muniPicker,
      el("div", { className: "field" }, [
        el("label", { for: "pec-area-pastagem", text: "Área de pastagem (ha)" }),
        el("input", { id: "pec-area-pastagem", name: "area_pastagem_ha", type: "text", inputmode: "decimal", value: "400,00", required: true }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pec-area-total", text: "Área total do imóvel (ha, opcional)" }),
        el("input", { id: "pec-area-total", name: "area_total_imovel_ha", type: "text", inputmode: "decimal", placeholder: "Ex.: 600,00" }),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "pec-zona", text: "Zona pecuária de referência (Anexo I — estimativa)" }),
        el("select", { id: "pec-zona", name: "zona_pecuaria" }, [
          el("option", { value: "zp1", text: "Zona 1 — 0,50 cab/ha (referência)" }),
          el("option", { value: "zp2", text: "Zona 2 — 0,35 cab/ha (referência)" }),
          el("option", { value: "zp3", text: "Zona 3 — 0,25 cab/ha (referência padrão)", selected: true }),
          el("option", { value: "zp4", text: "Zona 4 — 0,20 cab/ha (referência)" }),
          el("option", { value: "zp5", text: "Zona 5 — 0,15 cab/ha (referência)" }),
        ]),
      ]),
    ]),
    el("h3", { className: "mt-md", text: "2. Rebanho Agregado (cabeças)" }),
    el("div", { className: "form-grid" }, [
      makeIntField("pec-touros", "touros", "Touros (1,50 UA)", "2"),
      makeIntField("pec-vacas", "vacas", "Vacas adultas (1,00 UA)", "60"),
      makeIntField("pec-bois", "bois_terminacao", "Bois em terminação (1,00 UA)", "20"),
      makeIntField("pec-novilhos", "novilhos_recria", "Novilhos / recria (0,75 UA)", "0"),
      makeIntField("pec-bezerros", "bezerros", "Bezerros (0,40 UA)", "0"),
      makeIntField("pec-equinos", "equinos", "Equinos / muares (1,00 UA)", "0"),
      makeIntField("pec-bubalinos", "bubalinos", "Bubalinos (1,10 UA)", "0"),
      makeIntField("pec-ovinos", "ovinos_caprinos", "Ovinos / caprinos (0,10 UA · 0,25 ITR)", "20"),
    ]),
    el("details", { className: "mt-md" }, [
      el("summary", { text: "Aprofundar impacto no Grau de Utilização (GU) e alíquota do ITR (opcional)" }),
      el("div", { className: "form-grid mt-sm" }, [
        el("div", { className: "field" }, [
          el("label", { for: "pec-regiao", text: "Região de referência do ITR (se não escolher município)" }),
          el("select", { id: "pec-regiao", name: "regiao_itr" }, [
            el("option", { value: "", text: "Usar município selecionado (ou Demais)" }),
            el("option", { value: "amazonia_ocidental_pantanal", text: "Amazônia Ocidental / Pantanal (< 1.000 ha)" }),
            el("option", { value: "amazonia_oriental_semiarido", text: "Amazônia Oriental / Polígono das Secas (< 500 ha)" }),
            el("option", { value: "demais", text: "Demais municípios (< 200 ha)" }),
          ]),
        ]),
        el("div", { className: "field" }, [
          el("label", { for: "pec-override", text: "Índice oficial da Receita para o município (cab/ha, opcional)" }),
          el("input", { id: "pec-override", name: "indice_lotacao_override_cab_ha", type: "text", inputmode: "decimal", placeholder: "Preencha se souber o índice oficial" }),
        ]),
        el("div", { className: "field" }, [
          el("label", { for: "pec-area-outras", text: "Outras áreas utilizadas (ha, opcional)" }),
          el("input", { id: "pec-area-outras", name: "area_outras_utilizadas_ha", type: "text", inputmode: "decimal", value: "0,00" }),
        ]),
        el("div", { className: "field" }, [
          el("label", { for: "pec-area-aprov", text: "Área aproveitável total (ha, opcional)" }),
          el("input", { id: "pec-area-aprov", name: "area_aproveitavel_total_ha", type: "text", inputmode: "decimal", placeholder: "Para comparar GU do ITR" }),
        ]),
        el("div", { className: "field" }, [
          el("label", { for: "pec-area-trib", text: "Área tributável total (ha, opcional)" }),
          el("input", { id: "pec-area-trib", name: "area_tributavel_ha", type: "text", inputmode: "decimal", placeholder: "Para estimar VTNt" }),
        ]),
        el("div", { className: "field" }, [
          el("label", { for: "pec-vtn", text: "VTN total do imóvel (R$, opcional)" }),
          el("input", { id: "pec-vtn", name: "vtn_total_brl", type: "text", inputmode: "decimal", placeholder: "Ex.: 3000000,00" }),
        ]),
      ]),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Calcular lotação e ITR" }),
      el("button", {
        type: "button",
        className: "btn-secondary",
        text: "Simular Boi Gordo (@ e margem) →",
        onClick: () => switchTab("boi-gordo"),
      }),
      el("button", {
        type: "button",
        className: "btn-secondary",
        text: "Simular Pecuária Leiteira →",
        onClick: () => switchTab("pecuaria-leite"),
      }),
    ]),
  ]);

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const optStr = (k) => {
        const v = String(fd.get(k) || "").trim();
        return v ? v : null;
      };
      const reqInt = (k) => {
        const v = String(fd.get(k) || "0").trim();
        const n = Number(v);
        if (!Number.isInteger(n) || n < 0) throw new Error(`Valor inteiro inválido em ${k}.`);
        return n;
      };

      const codeMuniStr = optStr("code_muni");
      const muni = codeMuniStr ? appState.munis?.byCode.get(Number(codeMuniStr)) || null : null;
      const payload = {
        code_muni: codeMuniStr ? Number(codeMuniStr) : null,
        regiao_itr: optStr("regiao_itr"),
        area_total_imovel_ha: optStr("area_total_imovel_ha"),
        area_pastagem_ha: optStr("area_pastagem_ha"),
        area_outras_utilizadas_ha: optStr("area_outras_utilizadas_ha") || "0.00",
        area_aproveitavel_total_ha: optStr("area_aproveitavel_total_ha"),
        area_tributavel_ha: optStr("area_tributavel_ha"),
        vtn_total_brl: optStr("vtn_total_brl"),
        zona_pecuaria: String(fd.get("zona_pecuaria") || "zp3"),
        indice_lotacao_override_cab_ha: optStr("indice_lotacao_override_cab_ha"),
        touros: reqInt("touros"),
        vacas: reqInt("vacas"),
        bois_terminacao: reqInt("bois_terminacao"),
        novilhos_recria: reqInt("novilhos_recria"),
        bezerros: reqInt("bezerros"),
        equinos: reqInt("equinos"),
        bubalinos: reqInt("bubalinos"),
        ovinos_caprinos: reqInt("ovinos_caprinos"),
        competencia: appState.version || null,
      };

      const res = calcularPecuaria(payload, appState.params, muni, appState.version);
      const lot = res.lotacao_itr;
      const statusBadge = lot.dispensado_indice_lotacao
        ? el("span", { className: "badge", text: "Dispensado do índice ITR" })
        : lot.atende_lotacao_minima
          ? el("span", { className: "badge", text: "Atende lotação mínima ITR" })
          : el("span", { className: "badge badge-warn", text: "Abaixo do índice ITR" });

      resultBox.appendChild(
        el("div", { className: "panel-header" }, [
          el("h3", { text: res.municipio_nome ? `${res.municipio_nome}/${res.municipio_uf} — Lotação & ITR` : "Resumo — Lotação & ITR" }),
          statusBadge,
        ]),
      );
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: lot.motivo_enquadramento }));
      resultBox.appendChild(
        el("div", { className: "kpi-grid mt-sm" }, [
          makeKpi("Lotação manejo (Embrapa)", `${res.ua_por_ha.replace(".", ",")} UA/ha`, `${res.ua_total.replace(".", ",")} UA total`, true),
          makeKpi("Lotação ITR (IN 256/2002)", `${res.lotacao_itr_cab_ha.replace(".", ",")} cab/ha`, `${res.cabecas_ajustadas_itr.replace(".", ",")} cab. ajustadas`),
          makeKpi("Pastagem aceita ITR", `${lot.area_pastagem_aceita_itr_ha.replace(".", ",")} ha`, `de ${lot.area_pastagem_declarada_ha.replace(".", ",")} ha declarados`),
          makeKpi("Excedente não aceito", `${lot.excedente_pastagem_nao_aceita_ha.replace(".", ",")} ha`, `Limiar dispensa: ${lot.limiar_dispensa_ha.replace(".", ",")} ha`),
        ]),
      );
      resultBox.appendChild(el("div", { className: "alert-box is-info mt-sm", text: res.nota_ua_vs_itr }));

      if (res.impacto_gu_itr) {
        const imp = res.impacto_gu_itr;
        const impCls = imp.queda_faixa_gu ? "alert-box is-warn mt-sm" : "alert-box is-info mt-sm";
        let impTxt = `GU declarado: ${imp.gu_declarado_pct.replace(".", ",")}% (faixa ${imp.faixa_gu_declarada}) → GU aceito no ITR: ${imp.gu_aceito_itr_pct.replace(".", ",")}% (faixa ${imp.faixa_gu_aceita_itr}).`;
        if (imp.aliquota_itr_declarada_pct && imp.aliquota_itr_aceita_itr_pct) {
          impTxt += ` Alíquota ITR: ${imp.aliquota_itr_declarada_pct.replace(".", ",")}% → ${imp.aliquota_itr_aceita_itr_pct.replace(".", ",")}%.`;
        }
        if (imp.impacto_itr_brl !== null) {
          impTxt += ` Impacto estimado no imposto: ${rFormatBrl(imp.impacto_itr_brl)}.`;
        }
        resultBox.appendChild(el("div", { className: impCls, text: impTxt }));
      }

      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const enhanced = wrapReactivePanel({
    slug: "pecuaria",
    title: "Pecuária & Lotação ITR (UA/ha)",
    resultTitle: "Lotação de pastagem e ITR",
    badgeText: "UA Embrapa · IN 256/2002",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "area_total_imovel_ha",
    },
    legalNotice: AVISO_LEGAL_PECUARIA,
    onTriggerCompute: runCompute,
  });
  reactiveCtrl = enhanced.controller;
  return enhanced.section;
}

function buildPanelBoiGordo() {
  const resultBox = el("div", { id: "boi-gordo-result", className: "result-area", "aria-live": "polite" });

  const form = el("form", { className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Boi Gordo — Arrobas, Carcaça & Margem do Lote" }),
        el("p", {
          text: "Calcule arrobas líquidas (1 @ = 15 kg de carcaça), quebra de transporte, receita bruta, margem por lote e produtividade por hectare.",
        }),
      ]),
      el("span", { className: "badge", text: "Offline · 1 @ = 15 kg" }),
    ]),
    el("div", { className: "form-grid mt-sm" }, [
      el("div", { className: "field" }, [
        el("label", { for: "bg-qtd", text: "Cabeças no lote de venda" }),
        el("input", {
          id: "bg-qtd",
          name: "boi_qtd",
          type: "number",
          min: "1",
          max: "5000000",
          step: "1",
          inputmode: "numeric",
          value: "30",
        }),
      ]),
      makeDecInput("bg-pv", "boi_peso_vivo_medio_kg", "Peso vivo médio (kg)", "540,00", "Ex.: 540,00"),
      makeDecInput("bg-quebra", "boi_quebra_transporte_pct", "Quebra de transporte (%)", "6,00", "Ex.: 6,00"),
      makeDecInput("bg-rend", "boi_rendimento_carcaca_pct", "Rendimento de carcaça (%)", "52,00", "Ex.: 52,00"),
      makeDecInput("bg-preco", "boi_preco_arroba_brl", "Preço da arroba (R$)", "320,00", "Ex.: 320,00"),
      makeDecInput("bg-custo", "boi_custo_total_lote_brl", "Custo total do lote (R$, opcional)", "150000,00", "Ex.: 150000,00"),
      makeDecInput("bg-area", "area_pastagem_ha", "Área de pastagem do lote (ha)", "100,00", "Ex.: 100,00"),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Calcular arrobas e margem" }),
      el("button", {
        type: "button",
        className: "btn-secondary",
        text: "Conferir lotação de pastagem e ITR →",
        onClick: () => switchTab("pecuaria"),
      }),
    ]),
  ]);

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const optStr = (k) => {
        const v = String(fd.get(k) || "").trim();
        return v ? v : null;
      };
      const qtd = parseFormStrictInt(fd.get("boi_qtd"), "cabeças no lote");
      if (qtd < 1) throw new Error("Informe ao menos 1 cabeça no lote de venda.");

      const res = calcularPecuaria(
        {
          area_pastagem_ha: optStr("area_pastagem_ha") || "100.00",
          bois_terminacao: qtd,
          boi_gordo: {
            quantidade_cabecas_venda: qtd,
            peso_vivo_medio_kg: optStr("boi_peso_vivo_medio_kg"),
            quebra_transporte_pct: optStr("boi_quebra_transporte_pct") || "0.00",
            rendimento_carcaca_pct: optStr("boi_rendimento_carcaca_pct"),
            preco_arroba_brl: optStr("boi_preco_arroba_brl"),
            custo_total_lote_brl: optStr("boi_custo_total_lote_brl"),
          },
          competencia: appState.version || null,
        },
        appState.params,
        null,
        appState.version,
      );
      const bg = res.boi_gordo;
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Arrobas líquidas do lote",
            `${bg.arrobas_liquidas_lote.replace(".", ",")} @`,
            `${bg.arrobas_liquidas_cab.replace(".", ",")} @/cabeça (${bg.quantidade_cabecas_venda} cab.)`,
            true,
          ),
          makeKpi(
            "Receita bruta do lote",
            rFormatBrl(bg.receita_bruta_lote_brl),
            `${rFormatBrl(bg.preco_arroba_brl)}/@ · ${rFormatBrl(bg.receita_por_ha_brl)}/ha`,
            true,
          ),
          makeKpi(
            "Margem líquida do lote",
            bg.margem_lote_brl !== null ? rFormatBrl(bg.margem_lote_brl) : "Informe o custo",
            bg.margem_por_arroba_brl !== null ? `${rFormatBrl(bg.margem_por_arroba_brl)}/@` : "Custo total opcional",
          ),
          makeKpi(
            "Carcaça e produtividade",
            `${bg.peso_carcaca_kg.replace(".", ",")} kg/cab`,
            `${bg.arrobas_por_ha.replace(".", ",")} @/ha · pós-quebra ${bg.peso_vivo_pos_quebra_kg.replace(".", ",")} kg`,
          ),
        ]),
      );

      resultBox.appendChild(
        createResponsiveTable(
          document,
          ["Indicador do lote", "Valor calculado"],
          [
            ["Peso vivo médio informado", `${bg.peso_vivo_medio_kg.replace(".", ",")} kg`],
            ["Quebra de transporte", `${bg.quebra_transporte_pct.replace(".", ",")}%`],
            ["Peso vivo após quebra", `${bg.peso_vivo_pos_quebra_kg.replace(".", ",")} kg`],
            ["Rendimento de carcaça", `${bg.rendimento_carcaca_pct.replace(".", ",")}%`],
            ["Peso de carcaça por cabeça", `${bg.peso_carcaca_kg.replace(".", ",")} kg`],
            ["Arrobas por cabeça (15 kg)", `${bg.arrobas_liquidas_cab.replace(".", ",")} @`],
            ["Arrobas totais do lote", `${bg.arrobas_liquidas_lote.replace(".", ",")} @`],
            ["Receita bruta estimada", rFormatBrl(bg.receita_bruta_lote_brl)],
            ["Custo total informado", bg.custo_total_lote_brl !== null ? rFormatBrl(bg.custo_total_lote_brl) : "Não informado"],
            ["Margem estimada do lote", bg.margem_lote_brl !== null ? rFormatBrl(bg.margem_lote_brl) : "Não informado"],
          ],
          { className: "mt-sm" },
        ),
      );

      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "boi-gordo",
    title: "Boi Gordo — Arrobas & Margem",
    resultTitle: "Rendimento, arrobas e margem",
    badgeText: "1 @ = 15 kg carcaça",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "area_pastagem_ha",
    },
    legalNotice: AVISO_LEGAL_PECUARIA,
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelPecuariaLeite() {
  const resultBox = el("div", { id: "pecuaria-leite-result", className: "result-area", "aria-live": "polite" });

  const form = el("form", { className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Pecuária Leiteira — Margem & Ponto de Equilíbrio" }),
        el("p", {
          text: "Simule produção mensal (base padronizada de 30 dias), receita, margem por litro, resultado líquido mensal e volume mínimo diário para cobrir os custos fixos.",
        }),
      ]),
      el("span", { className: "badge", text: "Offline · Base 30 dias" }),
    ]),
    el("div", { className: "form-grid mt-sm" }, [
      makeDecInput("lt-prod", "leite_producao_diaria_litros", "Produção diária (L/dia)", "500,00", "Ex.: 500,00"),
      makeDecInput("lt-preco", "leite_preco_recebido_litro_brl", "Preço recebido por litro (R$)", "2,50", "Ex.: 2,50"),
      makeDecInput("lt-custo", "leite_custo_por_litro_brl", "Custo variável por litro (R$)", "1,80", "Ex.: 1,80"),
      makeDecInput("lt-fixo", "leite_custo_fixo_mensal_brl", "Custo fixo mensal (R$, opcional)", "4200,00", "Ex.: 4200,00"),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Calcular margem do leite" }),
      el("button", {
        type: "button",
        className: "btn-secondary",
        text: "Conferir lotação de pastagem e ITR →",
        onClick: () => switchTab("pecuaria"),
      }),
    ]),
  ]);

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const optStr = (k) => {
        const v = String(fd.get(k) || "").trim();
        return v ? v : null;
      };

      const res = calcularPecuaria(
        {
          area_pastagem_ha: "100.00",
          vacas: 20,
          leite: {
            producao_diaria_litros: optStr("leite_producao_diaria_litros"),
            custo_por_litro_brl: optStr("leite_custo_por_litro_brl"),
            preco_recebido_litro_brl: optStr("leite_preco_recebido_litro_brl"),
            custo_fixo_mensal_brl: optStr("leite_custo_fixo_mensal_brl"),
          },
          competencia: appState.version || null,
        },
        appState.params,
        null,
        appState.version,
      );
      const lt = res.leite;
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Margem mensal estimada",
            rFormatBrl(lt.margem_mensal_brl),
            `Base ${lt.dias_mes_base} dias · ${rFormatBrl(lt.margem_unitaria_litro_brl)}/L`,
            true,
          ),
          makeKpi(
            "Produção mensal",
            `${lt.producao_mensal_litros.replace(".", ",")} L`,
            `${lt.producao_diaria_litros.replace(".", ",")} L/dia × ${lt.dias_mes_base} dias`,
          ),
          makeKpi(
            "Receita bruta mensal",
            rFormatBrl(lt.receita_mensal_brl),
            `Preço: ${rFormatBrl(lt.preco_recebido_litro_brl)}/L`,
          ),
          makeKpi(
            "Ponto de equilíbrio",
            lt.ponto_equilibrio_litros_dia !== null
              ? `${lt.ponto_equilibrio_litros_dia.replace(".", ",")} L/dia`
              : "—",
            lt.custo_fixo_mensal_brl !== null
              ? `Cobertura do custo fixo (${rFormatBrl(lt.custo_fixo_mensal_brl)}/mês)`
              : "Informe o custo fixo mensal",
          ),
        ]),
      );

      resultBox.appendChild(
        createResponsiveTable(
          document,
          ["Componente mensal (30 dias)", "Valor"],
          [
            ["Receita bruta mensal", rFormatBrl(lt.receita_mensal_brl)],
            ["Custo variável mensal", rFormatBrl(lt.custo_variavel_mensal_brl)],
            ["Margem de contribuição unitária", `${rFormatBrl(lt.margem_unitaria_litro_brl)}/L`],
            ["Custo fixo mensal informado", lt.custo_fixo_mensal_brl !== null ? rFormatBrl(lt.custo_fixo_mensal_brl) : "R$ 0,00"],
            ["Resultado líquido estimado (30 dias)", rFormatBrl(lt.margem_mensal_brl)],
          ],
          { className: "mt-sm" },
        ),
      );

      const leiteAlerts = (res.alertas || []).filter(
        (a) => typeof a === "string" && /leite|equil[ií]brio|30 dias/i.test(a),
      );
      if (leiteAlerts.length > 0) {
        const alertsEl = makeAlertsList(leiteAlerts);
        if (alertsEl) resultBox.appendChild(alertsEl);
      }
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "pecuaria-leite",
    title: "Pecuária Leiteira — Margem & Equilíbrio",
    resultTitle: "Fluxo mensal (30 dias) e equilíbrio",
    badgeText: "Base 30 dias/mês",
    form,
    resultBox,
    legalNotice: AVISO_LEGAL_PECUARIA,
    onTriggerCompute: runCompute,
  }).section;
}

function makeDecInput(id, name, label, value = "", placeholder = "") {
  return el("div", { className: "field" }, [
    el("label", { for: id, text: label }),
    el("input", {
      id,
      name,
      type: "text",
      inputmode: "decimal",
      value,
      placeholder,
    }),
  ]);
}

function buildPanelCalagem() {
  const resultBox = el("div", { id: "calagem-result", className: "result-area", "aria-live": "polite" });

  const form = el("form", { className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Calagem de Solo (IAC & 5ª Aproximação)" }),
        el("p", {
          text: "Calcule a necessidade de calcário (t/ha e total na área) pelo método de saturação por bases (V1 → V2) ou Al³⁺ / Ca+Mg.",
        }),
      ]),
      el("span", { className: "badge", text: "Offline · Análise de solo" }),
    ]),
    el("div", { className: "form-grid mt-sm" }, [
      el("div", { className: "field" }, [
        el("label", { for: "cal-metodo", text: "Método de cálculo" }),
        el("select", { id: "cal-metodo", name: "cal_metodo" }, [
          el("option", { value: "saturacao_bases", text: "Saturação por bases (V1 → V2, IAC)" }),
          el("option", { value: "aluminio_ca_mg", text: "Al³⁺ / Ca+Mg (5ª Aproximação)" }),
        ]),
      ]),
      makeDecInput("cal-prnt", "cal_prnt_pct", "PRNT do calcário (%)", "80,00", "Ex.: 80,00"),
      makeDecInput("cal-area", "cal_area_ha", "Área do talhão (ha, opcional)", "50,00", "Ex.: 50,00"),
    ]),
    el("div", { className: "form-grid mt-sm", "data-show-when": "cal_metodo=saturacao_bases" }, [
      makeDecInput("cal-v1", "cal_v1_pct", "V1 atual (%)", "35,00", "Ex.: 35,00"),
      makeDecInput("cal-v2", "cal_v2_pct", "V2 desejado (%)", "60,00", "Ex.: 60,00"),
      makeDecInput("cal-ctc", "cal_ctc_cmolc_dm3", "CTC pH 7,0 (cmolc/dm³)", "8,00", "Ex.: 8,00"),
    ]),
    el("div", { className: "form-grid mt-sm", "data-show-when": "cal_metodo=aluminio_ca_mg" }, [
      makeDecInput("cal-al", "cal_al_cmolc_dm3", "Al³⁺ trocável (cmolc/dm³)", "1,20", "Ex.: 1,20"),
      makeDecInput("cal-camg", "cal_ca_mg_cmolc_dm3", "Ca²⁺ + Mg²⁺ (cmolc/dm³)", "1,00", "Ex.: 1,00"),
      makeDecInput("cal-y", "cal_y_fator", "Fator Y (opcional, padrão 2,00)", "", "2,00"),
      makeDecInput("cal-x", "cal_x_meta_ca_mg", "Meta X Ca+Mg (opcional, padrão 2,00)", "", "2,00"),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Calcular calagem" }),
    ]),
  ]);

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const optStr = (k) => {
        const v = String(fd.get(k) ?? "").trim();
        return v ? v : null;
      };
      const metodo = String(fd.get("cal_metodo") || "saturacao_bases");
      const calagemPayload =
        metodo === "saturacao_bases"
          ? {
              metodo,
              v1_pct: optStr("cal_v1_pct"),
              v2_pct: optStr("cal_v2_pct"),
              ctc_cmolc_dm3: optStr("cal_ctc_cmolc_dm3"),
              prnt_pct: optStr("cal_prnt_pct"),
              area_ha: optStr("cal_area_ha"),
            }
          : {
              metodo,
              al_cmolc_dm3: optStr("cal_al_cmolc_dm3"),
              ca_mg_cmolc_dm3: optStr("cal_ca_mg_cmolc_dm3"),
              y_fator: optStr("cal_y_fator"),
              x_meta_ca_mg: optStr("cal_x_meta_ca_mg"),
              prnt_pct: optStr("cal_prnt_pct"),
              area_ha: optStr("cal_area_ha"),
            };

      const res = calcularCampoUtil({ calagem: calagemPayload }, appState.params, appState.version);
      const c = res.calagem;
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Necessidade de calcário",
            `${c.necessidade_t_ha.replace(".", ",")} t/ha`,
            `PRNT ${c.prnt_pct.replace(".", ",")}%`,
            true,
          ),
          makeKpi(
            "Total na área",
            c.necessidade_total_t !== null ? `${c.necessidade_total_t.replace(".", ",")} t` : "—",
            c.area_ha !== null ? `Área: ${c.area_ha.replace(".", ",")} ha` : "Informe a área em ha",
          ),
          makeKpi(
            "Método aplicado",
            metodo === "saturacao_bases" ? "Saturação por bases" : "Al³⁺ / Ca+Mg",
            `Base ${res.versao_parametros}`,
          ),
        ]),
      );
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: humanizeErrorFields(c.nota_formula) }));
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "calagem",
    title: "Calagem de Solo",
    resultTitle: "Necessidade de calcário",
    badgeText: "IAC · 5ª Aproximação",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "cal_area_ha",
    },
    legalNotice: AVISO_LEGAL_CAMPO_UTIL,
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelSemeadura() {
  const resultBox = el("div", { id: "semeadura-result", className: "result-area", "aria-live": "polite" });

  const form = el("form", { className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Taxa de Semeadura (VC%, Sementes/m e kg/ha)" }),
        el("p", {
          text: "Regule a plantadeira a partir da população desejada (plantas/ha) ou de sementes por metro linear com germinação, pureza e PMS.",
        }),
      ]),
      el("span", { className: "badge", text: "Offline · Plantadeira" }),
    ]),
    el("div", { className: "form-grid mt-sm" }, [
      el("div", { className: "field" }, [
        el("label", { for: "sem-modo", text: "Modo de entrada" }),
        el("select", { id: "sem-modo", name: "sem_modo" }, [
          el("option", { value: "populacao_ha", text: "A partir da população desejada (plantas/ha)" }),
          el("option", { value: "sementes_metro", text: "A partir de sementes por metro linear" }),
        ]),
      ]),
      el("div", { "data-show-when": "sem_modo=populacao_ha" }, [
        makeDecInput("sem-pop", "sem_pop_ha", "População desejada (plantas/ha)", "280000", "Ex.: 280000"),
      ]),
      el("div", { "data-show-when": "sem_modo=sementes_metro" }, [
        makeDecInput("sem-metro", "sem_metro", "Sementes brutas por metro linear", "15", "Ex.: 15"),
      ]),
      makeDecInput("sem-esp", "sem_esp_m", "Espaçamento entre linhas (m)", "0,45", "Ex.: 0,45"),
      makeDecInput("sem-germ", "sem_germ_pct", "Germinação (%)", "90,00", "Ex.: 90,00"),
      makeDecInput("sem-pur", "sem_pur_pct", "Pureza (%)", "98,00", "Ex.: 98,00"),
      makeDecInput("sem-pms", "sem_pms_g", "PMS — peso de mil sementes (g)", "150,00", "Ex.: 150,00"),
      makeDecInput("sem-area", "sem_area_ha", "Área a plantar (ha, opcional)", "50,00", "Ex.: 50,00"),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Calcular semeadura" }),
    ]),
  ]);

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const optStr = (k) => {
        const v = String(fd.get(k) ?? "").trim();
        return v ? v : null;
      };
      const modo = String(fd.get("sem_modo") || "populacao_ha");
      const semPayload = {
        espacamento_linhas_m: optStr("sem_esp_m"),
        germinacao_pct: optStr("sem_germ_pct"),
        pureza_pct: optStr("sem_pur_pct"),
        pms_gramas: optStr("sem_pms_g"),
        area_ha: optStr("sem_area_ha"),
      };
      if (modo === "populacao_ha") {
        semPayload.populacao_desejada_plantas_ha = optStr("sem_pop_ha");
      } else {
        semPayload.sementes_por_metro_linear = optStr("sem_metro");
      }

      const res = calcularCampoUtil({ semeadura: semPayload }, appState.params, appState.version);
      const s = res.semeadura;
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Sementes (kg/ha)",
            `${s.kg_por_ha.replace(".", ",")} kg/ha`,
            `Valor Cultural: ${s.valor_cultural_pct.replace(".", ",")}%`,
            true,
          ),
          makeKpi(
            "Sementes brutas/m",
            `${s.sementes_brutas_m.replace(".", ",")}`,
            `${s.sementes_viaveis_m.replace(".", ",")} viáveis/m`,
          ),
          makeKpi(
            "Plantas esperadas/ha",
            `${s.plantas_esperadas_ha.replace(".", ",")}`,
            `${s.metros_lineares_por_ha.replace(".", ",")} m lineares/ha`,
          ),
          makeKpi(
            "Total na área",
            s.kg_total !== null ? `${s.kg_total.replace(".", ",")} kg` : "—",
            s.area_ha !== null ? `Área: ${s.area_ha.replace(".", ",")} ha` : "Informe a área em ha",
          ),
        ]),
      );
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: humanizeErrorFields(s.nota_formula) }));
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "semeadura",
    title: "Taxa de Semeadura",
    resultTitle: "Regulagem da plantadeira",
    badgeText: "Valor Cultural & kg/ha",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "sem_area_ha",
    },
    legalNotice: AVISO_LEGAL_CAMPO_UTIL,
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelCalibracaoPulverizador() {
  const resultBox = el("div", {
    id: "calibracao-pulverizador-result",
    className: "result-area",
    "aria-live": "polite",
  });

  const form = el("form", { className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Calibração Hidráulica de Pulverizador" }),
        el("p", {
          text: "Calcule volume de calda (L/ha), autonomia do tanque e número de viagens com aritmética exata.",
        }),
      ]),
      el("span", { className: "badge badge-warn", text: "Lei nº 14.785/2023" }),
    ]),
    el("div", {
      className: "alert-box is-warn mt-sm",
      text: "Cálculo estritamente físico/hidráulico (vazão, velocidade, espaçamento e tanque). Não recomenda defensivos, princípios ativos ou doses comerciais — toda aplicação exige Receita Agronômica emitida por profissional habilitado (Lei nº 14.785/2023).",
    }),
    el("div", { className: "form-grid mt-sm" }, [
      makeDecInput("calib-q", "calib_q", "Vazão por bico (L/min)", "0,80", "Ex.: 0,80"),
      makeDecInput("calib-v", "calib_v", "Velocidade de deslocamento (km/h)", "6,00", "Ex.: 6,00"),
      makeDecInput("calib-e", "calib_e", "Espaçamento entre bicos (m)", "0,50", "Ex.: 0,50"),
      makeDecInput("calib-tq", "calib_tanque", "Volume do tanque (L, opcional)", "2000", "Ex.: 2000"),
      makeDecInput("calib-area", "calib_area_ha", "Área a pulverizar (ha, opcional)", "50", "Ex.: 50"),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Calcular volume de calda" }),
      el("button", {
        type: "button",
        className: "btn-secondary",
        text: "Conferir janela climática (Delta-T 72h) →",
        onClick: () => switchTab("delta-t-clima"),
      }),
    ]),
  ]);

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const optStr = (k) => {
        const v = String(fd.get(k) ?? "").trim();
        return v ? v : null;
      };
      const res = calcularCampoUtil(
        {
          calibracao: {
            vazao_bico_l_min: optStr("calib_q"),
            velocidade_km_h: optStr("calib_v"),
            espacamento_bicos_m: optStr("calib_e"),
            volume_tanque_l: optStr("calib_tanque"),
            area_ha: optStr("calib_area_ha"),
          },
        },
        appState.params,
        appState.version,
      );
      const cal = res.calibracao;
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi("Volume de calda", `${cal.volume_calda_l_ha.replace(".", ",")} L/ha`, cal.nota_formula, true),
          makeKpi(
            "Autonomia do tanque",
            cal.autonomia_ha_tanque !== null ? `${cal.autonomia_ha_tanque.replace(".", ",")} ha/tanque` : "—",
            cal.volume_tanque_l !== null ? `Tanque de ${cal.volume_tanque_l.replace(".", ",")} L` : "Informe o tanque",
          ),
          makeKpi(
            "Volume total de calda",
            cal.volume_total_l !== null ? `${cal.volume_total_l.replace(".", ",")} L` : "—",
            cal.area_ha !== null ? `Área: ${cal.area_ha.replace(".", ",")} ha` : "Informe a área",
          ),
          makeKpi(
            "Viagens de tanque",
            cal.tanques_viagens_inteiras !== null ? `${cal.tanques_viagens_inteiras} viagem(ns)` : "—",
            cal.tanques_necessarios !== null ? `${cal.tanques_necessarios.replace(".", ",")} tanques exatos` : "",
          ),
        ]),
      );
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "calibracao-pulverizador",
    title: "Calibração de Pulverizador",
    resultTitle: "Volume de calda e autonomia",
    badgeText: "Físico/hidráulico · L/ha",
    form,
    resultBox,
    sessionBindings: {
      area_total_ha: "calib_area_ha",
    },
    legalNotice: AVISO_LEGAL_CAMPO_UTIL,
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelMedidasAgrarias() {
  const resultBox = el("div", { id: "medidas-agrarias-result", className: "result-area", "aria-live": "polite" });

  const convCatSelect = el("select", { id: "med-conv-cat", name: "conv_categoria" }, [
    el("option", { value: "area", text: "Área (hectare, alqueires, tarefas, quadra RS)" }),
    el("option", { value: "massa", text: "Massa / peso (kg, arroba, saca 60 kg, tonelada)" }),
  ]);

  const convOrigSelect = el("select", { id: "med-conv-orig", name: "conv_origem" });
  const syncConvUnits = () => {
    const prev = convOrigSelect.value;
    clear(convOrigSelect);
    const isArea = convCatSelect.value === "area";
    const list = isArea ? UNIDADES_AREA : UNIDADES_MASSA;
    const labels = isArea ? AREA_LABELS : MASSA_LABELS;
    const desired = list.includes(prev) ? prev : isArea ? "alqueire_paulista" : "saca_60kg";
    for (const u of list) {
      convOrigSelect.appendChild(el("option", { value: u, text: labels[u], selected: u === desired }));
    }
  };
  convCatSelect.addEventListener("change", syncConvUnits);
  syncConvUnits();

  const form = el("form", { className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Conversor de Medidas Agrárias Regionais" }),
        el("p", {
          text: "Converta alqueire paulista, mineiro/goiano, baiano, do norte, tarefas, quadra gaúcha, arrobas e sacas de 60 kg sem erro de arredondamento.",
        }),
      ]),
      el("span", { className: "badge", text: "Offline · Exato" }),
    ]),
    el("div", { className: "form-grid mt-sm" }, [
      el("div", { className: "field" }, [
        el("label", { for: "med-conv-cat", text: "Categoria" }),
        convCatSelect,
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "med-conv-orig", text: "Unidade de origem" }),
        convOrigSelect,
      ]),
      makeDecInput("med-conv-val", "conv_valor", "Valor a converter", "10", "Ex.: 10"),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Converter agora" }),
    ]),
  ]);

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const categoria = String(fd.get("conv_categoria") || "area");
      const validList = categoria === "area" ? UNIDADES_AREA : UNIDADES_MASSA;
      let unidadeOrigem = String(fd.get("conv_origem") || "");
      if (!validList.includes(unidadeOrigem)) {
        syncConvUnits();
        unidadeOrigem = convOrigSelect.value;
      }
      const valor = String(fd.get("conv_valor") ?? "").trim() || "0";

      const res = calcularCampoUtil(
        {
          conversao: {
            categoria,
            unidade_origem: unidadeOrigem,
            valor,
          },
        },
        appState.params,
        appState.version,
      );
      const conv = res.conversao;
      const labels = conv.categoria === "area" ? AREA_LABELS : MASSA_LABELS;
      const baseKey = conv.categoria === "area" ? "hectare" : "quilograma";
      const baseUnit = conv.categoria === "area" ? "ha" : "kg";
      const baseVal = conv.conversoes[baseKey] || "0";

      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Valor informado",
            `${valor.replace(".", ",")}`,
            labels[conv.unidade_origem] || conv.unidade_origem,
            true,
          ),
          makeKpi(
            conv.categoria === "area" ? "Equivalente em hectares" : "Equivalente em quilogramas",
            `${baseVal.replace(".", ",")} ${baseUnit}`,
            `Base métrica (${res.versao_parametros})`,
          ),
        ]),
      );

      const rows = Object.entries(conv.conversoes).map(([u, v]) => [labels[u] || u, v.replace(".", ",")]);
      resultBox.appendChild(
        createResponsiveTable(document, ["Unidade", "Equivalência exata"], rows, { className: "mt-sm" }),
      );
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  const pendingConvOrigem =
    appState.pendingShareState?.format === "ecobr-v1" &&
    (!appState.pendingShareState.slug || appState.pendingShareState.slug === "medidas-agrarias")
      ? String(appState.pendingShareState.fields?.conv_origem || "").trim()
      : "";

  return wrapReactivePanel({
    slug: "medidas-agrarias",
    title: "Medidas Agrárias Regionais",
    resultTitle: "Tabela de equivalência exata",
    badgeText: "Alqueires · Tarefas · Sacas",
    form,
    resultBox,
    legalNotice: AVISO_LEGAL_CAMPO_UTIL,
    onAfterHydrate: () => {
      syncConvUnits();
      const validList = convCatSelect.value === "area" ? UNIDADES_AREA : UNIDADES_MASSA;
      if (pendingConvOrigem && validList.includes(pendingConvOrigem)) {
        convOrigSelect.value = pendingConvOrigem;
      }
    },
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelCampoUtil() {
  const splitCards = [
    {
      slug: "calagem",
      title: "Calagem de Solo",
      badge: "IAC · 5ª Aproximação",
      desc: "Necessidade de calcário em t/ha e total no talhão por saturação por bases (V1 → V2) ou Al³⁺ / Ca+Mg.",
    },
    {
      slug: "semeadura",
      title: "Taxa de Semeadura",
      badge: "VC% · kg/ha",
      desc: "Regulagem da plantadeira: valor cultural, sementes brutas/m, população esperada e total de sementes em kg.",
    },
    {
      slug: "calibracao-pulverizador",
      title: "Calibração de Pulverizador",
      badge: "Lei nº 14.785/2023",
      desc: "Cálculo estritamente físico/hidráulico de volume de calda (L/ha), autonomia do tanque e viagens.",
    },
    {
      slug: "medidas-agrarias",
      title: "Medidas Agrárias Regionais",
      badge: "Alqueires · Sacas",
      desc: "Conversão exata entre hectares, alqueires (SP/MG/BA/Norte), tarefas, quadra RS, arrobas e sacas de 60 kg.",
    },
  ];

  const grid = el(
    "div",
    { className: "hub-grid mt-md" },
    splitCards.map((item) =>
      el(
        "a",
        {
          className: "hub-card",
          href: `${APP_ROOT_URL.href}#${item.slug}`,
          onClick: (ev) => {
            ev.preventDefault();
            switchTab(item.slug);
          },
        },
        [
          el("div", { className: "hub-card-top" }, [
            el("span", { className: "hub-card-title", text: item.title }),
            el("span", { className: "badge", text: item.badge }),
          ]),
          el("p", { className: "hub-card-summary mt-sm", text: item.desc }),
        ],
      ),
    ),
  );

  return el("section", { id: "panel-campo-util", className: "panel" }, [
    el("div", { className: "panel-header" }, [
      el("div", {}, [
        el("h2", { text: "Canivete Agronômico — agora em 4 ferramentas dedicadas" }),
        el("p", {
          text: "Separamos cada cálculo agronômico em sua própria tela rápida e offline, com atualização automática ao digitar e compartilhamento por link.",
        }),
      ]),
      el("span", { className: "badge badge-info", text: "Compatibilidade" }),
    ]),
    grid,
    el("div", { className: "actions-row mt-md" }, [
      el("button", {
        type: "button",
        className: "btn-secondary",
        text: "← Voltar ao catálogo completo (26 ferramentas)",
        onClick: () => switchTab("hub"),
      }),
    ]),
  ]);
}

function buildPanelEnergiaIrrigacao() {
  const resultBox = el("div", { className: "result-area", "aria-live": "polite" });

  const makeCheck = (id, name, label, checked = false) =>
    el("label", { className: "checkbox-row", for: id }, [
      el("input", { id, name, type: "checkbox", checked }),
      el("span", { text: label }),
    ]);

  const form = el("form", { className: "panel" }, [
    el("h3", { text: "Energia Elétrica Rural & Irrigação (REN ANEEL nº 1.000/2021)" }),
    el("p", { className: "small-muted" }, [
      "Simule o desconto oficial sobre TUSD + TE para ",
      el("strong", { text: "8h30/dia" }),
      " em irrigação e aquicultura. Não informe número de unidade consumidora, instalação, medidor ou fatura PDF.",
    ]),
    el("div", { className: "form-grid mt-md" }, [
      makeDecInput("ei-potencia", "potencia_valor", "Potência do motor/bomba", "10", "Ex.: 10"),
      el("div", { className: "field" }, [
        el("label", { for: "ei-unidade", text: "Unidade da potência" }),
        el("select", { id: "ei-unidade", name: "unidade_potencia" }, [
          el("option", { value: "cv", text: "cv (1 cv = 0,7355 kW)", selected: true }),
          el("option", { value: "kw", text: "kW" }),
        ]),
      ]),
      makeDecInput(
        "ei-rendimento",
        "rendimento_motor_pct",
        "Rendimento do motor (%)",
        "85,00",
        "Ex.: 85,00 (padrão 100%)",
      ),
      makeDecInput(
        "ei-horas-dia",
        "horas_diarias_totais",
        "Horas totais por dia",
        "10,00",
        "Ex.: 10,00",
      ),
      makeDecInput(
        "ei-horas-ben",
        "horas_diarias_beneficio",
        "Horas/dia no horário especial (opcional)",
        "",
        "Vazio = até 8,50 h/dia",
      ),
      el("div", { className: "field" }, [
        el("label", { for: "ei-dias", text: "Dias de operação no mês" }),
        el("input", {
          id: "ei-dias",
          name: "dias_mes",
          type: "number",
          min: "1",
          max: "31",
          step: "1",
          value: "30",
        }),
      ]),
      makeDecInput(
        "ei-tarifa",
        "tarifa_brl_kwh",
        "Tarifa cheia R$/kWh sem desconto (opcional)",
        "",
        "Vazio = mediana ilustrativa R$ 0,80",
      ),
      el("div", { className: "field" }, [
        el("label", { for: "ei-atividade", text: "Atividade" }),
        el("select", { id: "ei-atividade", name: "atividade" }, [
          el("option", { value: "irrigacao", text: "Irrigação", selected: true }),
          el("option", { value: "aquicultura", text: "Aquicultura" }),
        ]),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ei-regiao", text: "Região tarifária (art. 186)" }),
        el(
          "select",
          { id: "ei-regiao", name: "regiao_tarifaria" },
          REGIOES_TARIFARIAS.map((key) =>
            el("option", {
              value: key,
              text: REGIAO_LABELS[key],
              selected: key === "demais_regioes",
            }),
          ),
        ),
      ]),
      el("div", { className: "field" }, [
        el("label", { for: "ei-grupo", text: "Grupo tarifário" }),
        el("select", { id: "ei-grupo", name: "grupo_tarifario" }, [
          el("option", { value: "grupo_b", text: "Grupo B (baixa tensão)", selected: true }),
          el("option", { value: "grupo_a", text: "Grupo A (alta/média tensão)" }),
        ]),
      ]),
      makeDecInput(
        "ei-investimento",
        "investimento_automacao_brl",
        "Investimento em timer/automação (R$, opcional)",
        "",
        "Ex.: 2500,00",
      ),
    ]),
    el("div", { className: "form-grid mt-md" }, [
      makeCheck("ei-classe-rural", "classe_rural_ativa", "Subclasse rural ativa (B2 / Grupo A Rural)"),
      makeCheck("ei-licenca", "possui_licenca_ambiental", "Possui licença ambiental vigente"),
      makeCheck("ei-outorga", "possui_outorga_agua", "Possui outorga de uso da água vigente"),
      makeCheck("ei-dispensa", "dispensa_licenca_ou_outorga", "Possui dispensa legal de licença/outorga"),
      makeCheck(
        "ei-medicao",
        "medicao_separada_ou_programada",
        "Medição separada/programada com horários registrados em contrato",
      ),
      makeCheck(
        "ei-bess",
        "inclui_carregamento_bateria_bess",
        "Circuito inclui carregamento de baterias (BESS)",
      ),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Simular economia" }),
    ]),
  ]);

  const STATUS_BADGE = {
    ok: { cls: "badge", label: "OK" },
    pendente: { cls: "badge badge-warn", label: "Pendente" },
    atencao: { cls: "badge badge-info", label: "Atenção" },
    bloqueante: { cls: "badge badge-danger", label: "Bloqueante" },
  };

  const runCompute = () => {
    const piiErr = guardFormTextInputs(form);
    if (piiErr) return showPiiError(resultBox, piiErr);
    clear(resultBox);
    try {
      const fd = new FormData(form);
      const optStr = (key) => {
        const raw = String(fd.get(key) ?? "").trim();
        return raw || null;
      };
      const diasRaw = String(fd.get("dias_mes") ?? "30").trim();
      const diasNum = /^\d+$/.test(diasRaw) ? Number.parseInt(diasRaw, 10) : diasRaw;

      const payload = {
        potencia_valor: optStr("potencia_valor"),
        unidade_potencia: String(fd.get("unidade_potencia") || "cv"),
        rendimento_motor_pct: optStr("rendimento_motor_pct") ?? "100.00",
        horas_diarias_totais: optStr("horas_diarias_totais"),
        horas_diarias_beneficio: optStr("horas_diarias_beneficio"),
        dias_mes: diasNum,
        tarifa_brl_kwh: optStr("tarifa_brl_kwh"),
        atividade: String(fd.get("atividade") || "irrigacao"),
        regiao_tarifaria: String(fd.get("regiao_tarifaria") || "demais_regioes"),
        grupo_tarifario: String(fd.get("grupo_tarifario") || "grupo_b"),
        investimento_automacao_brl: optStr("investimento_automacao_brl"),
        classe_rural_ativa: Boolean(fd.get("classe_rural_ativa")),
        possui_licenca_ambiental: Boolean(fd.get("possui_licenca_ambiental")),
        possui_outorga_agua: Boolean(fd.get("possui_outorga_agua")),
        dispensa_licenca_ou_outorga: Boolean(fd.get("dispensa_licenca_ou_outorga")),
        medicao_separada_ou_programada: Boolean(fd.get("medicao_separada_ou_programada")),
        inclui_carregamento_bateria_bess: Boolean(fd.get("inclui_carregamento_bateria_bess")),
      };

      const res = calcularEnergiaIrrigacao(payload, appState.params, appState.version);
      resultBox.appendChild(
        el("div", { className: "kpi-grid" }, [
          makeKpi(
            "Economia mensal",
            rFormatBrl(res.economia_mensal_brl),
            `${fmtPctBr(res.desconto_pct)}% sobre ${res.consumo_mensal_beneficio_kwh.replace(".", ",")} kWh`,
            true,
          ),
          makeKpi(
            "Economia anual",
            rFormatBrl(res.economia_anual_brl),
            "12 meses de operação igual",
            true,
          ),
          makeKpi(
            "Custo mensal com benefício",
            rFormatBrl(res.custo_com_beneficio_mensal_brl),
            `Sem benefício: ${rFormatBrl(res.custo_sem_beneficio_mensal_brl)}`,
          ),
          makeKpi(
            "Potência elétrica da rede",
            `${res.potencia_eletrica_kw.replace(".", ",")} kW`,
            `Mecânica ${res.potencia_mecanica_kw.replace(".", ",")} kW · η ${res.rendimento_motor_pct.replace(".", ",")}%`,
          ),
          makeKpi(
            "Horas com benefício / dia",
            `${res.horas_beneficio_aplicadas.replace(".", ",")} h/dia`,
            `Teto legal ${res.horas_beneficio_limite_legal.replace(".", ",")} h · fora ${res.horas_fora_beneficio.replace(".", ",")} h`,
          ),
          makeKpi(
            "Payback simples (automação)",
            res.payback_simples_meses !== null
              ? `${res.payback_simples_meses.replace(".", ",")} meses`
              : "—",
            res.investimento_automacao_brl !== null
              ? `Investimento: ${rFormatBrl(res.investimento_automacao_brl)}`
              : "Informe o investimento opcional",
          ),
        ]),
      );
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: humanizeErrorFields(res.nota_formula) }));
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: humanizeErrorFields(res.nota_extincao_b2_rural) }));

      resultBox.appendChild(
        el("div", { className: "alert-box is-info mt-sm" }, [
          el("strong", { text: "Reclamação ou dúvida sobre o benefício rural? " }),
          "Peça o enquadramento na distribuidora com seu protocolo. Se houver negativa indevida, registre na Ouvidoria da ANEEL pelo telefone ",
          el("a", { href: "tel:167", text: "167 (ANEEL — ligação gratuita)" }),
          ".",
        ]),
      );

      resultBox.appendChild(el("h4", { className: "mt-md", text: "Checklist de enquadramento e manutenção" }));
      const checklistRows = res.checklist_enquadramento.map((item) => {
        const meta = STATUS_BADGE[item.status] || STATUS_BADGE.atencao;
        return [
          el("span", { className: meta.cls, text: meta.label }),
          el("div", {}, [
            el("strong", { text: item.titulo }),
            el("p", { className: "small-muted", text: `${humanizeErrorFields(item.detalhe)} (${item.base_legal})` }),
          ]),
        ];
      });
      resultBox.appendChild(
        createResponsiveTable(document, ["Status", "Requisito / Orientação"], checklistRows, { className: "mt-sm" }),
      );

      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) resultBox.appendChild(alertsEl);
      resultBox.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) resultBox.appendChild(cits);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  return wrapReactivePanel({
    slug: "energia-irrigacao",
    title: "Energia Rural & Irrigação",
    resultTitle: "Economia tarifária e enquadramento",
    badgeText: "REN ANEEL nº 1.000/2021",
    form,
    resultBox,
    onTriggerCompute: runCompute,
  }).section;
}

function buildPanelDeltaTClima() {
  const DT_BADGE = {
    ideal: { cls: "badge dt-badge-ideal", rowCls: "dt-row-ideal", label: "Ideal" },
    atencao: { cls: "badge dt-badge-atencao", rowCls: "dt-row-atencao", label: "Atenção" },
    evitar: { cls: "badge dt-badge-evitar", rowCls: "dt-row-evitar", label: "Evitar" },
  };
  const fmtBr = (v) => String(v ?? "").replace(".", ",");
  const fmtHoraBr = (isoStr) => {
    const raw = String(isoStr || "");
    const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(raw);
    if (!m) return raw;
    return `${m[3]}/${m[2]} ${m[4]}`;
  };

  let pickedMuni = appState.selectedMuni;
  const resultBox = el("div", { id: "dt-result", "aria-live": "polite" });
  const forecastBox = el("div", { id: "dt-forecast-result", "aria-live": "polite" });

  const form = el("form", { className: "panel mt-md", id: "form-delta-t-clima" }, [
    el("h3", { text: "Janela Meteorológica de Pulverização — Delta-T (100% offline)" }),
    el("p", {
      className: "small-muted",
      text:
        "Informe temperatura, umidade relativa, vento e chuva para calcular o bulbo úmido " +
        "(aproximação psicrométrica de Stull, 2011) e o Delta-T (T − Tw) segundo faixas " +
        "operacionais educativas (Embrapa / FAO). Não recomenda defensivo, bico, pressão ou " +
        "dose (Lei nº 14.785/2023).",
    }),
    el("div", { className: "dt-legend", "aria-label": "Legenda de classificação" }, [
      el("span", { className: "badge dt-badge-ideal", text: "Ideal: ΔT 2–8 °C · Vento 3–10 km/h" }),
      el("span", { className: "badge dt-badge-atencao", text: "Atenção: ΔT 8–10 °C · Vento <3 ou 10–15" }),
      el("span", { className: "badge dt-badge-evitar", text: "Evitar: ΔT <2 ou >10 · Vento >15 · Chuva ≥0,10 mm/h" }),
    ]),
    el("div", { className: "form-grid mt-md" }, [
      makeDecInput("dt-temp", "temperatura_c", "Temperatura do ar (°C)", "24,00", "Ex.: 24,00 (-20 a 60)"),
      makeDecInput(
        "dt-rh",
        "umidade_relativa_pct",
        "Umidade relativa (%)",
        "55,00",
        "Ex.: 55,00 (1 a 100)",
      ),
      makeDecInput("dt-vento", "vento_kmh", "Velocidade do vento (km/h)", "6,00", "Ex.: 6,00 (0 a 150)"),
      makeDecInput(
        "dt-chuva",
        "precipitacao_mm_h",
        "Precipitação (mm/h)",
        "0,00",
        "Ex.: 0,00 (0 a 500)",
      ),
    ]),
    el("div", { className: "actions-row mt-md" }, [
      el("button", { type: "submit", className: "btn btn-primary", text: "Calcular Delta-T (offline)" }),
    ]),
  ]);

  const muniPicker = makeMuniPicker("dt-muni", pickedMuni, (m) => {
    pickedMuni = m;
    appState.selectedMuni = m;
  });

  const btnForecast = el("button", {
    type: "button",
    className: "btn btn-secondary",
    id: "btn-dt-forecast",
    text: "Consultar previsão 72h (centróide IBGE)",
  });

  const onlineCard = el("div", { className: "panel mt-md", id: "dt-online-card" }, [
    el("h3", { text: "Previsão 72h no centróide municipal IBGE (opcional)" }),
    el("p", {
      className: "small-muted",
      text:
        "Ao clicar no botão abaixo, o navegador consulta a API pública Open-Meteo usando " +
        "apenas o centróide público do município IBGE selecionado (sem GPS do navegador e sem " +
        "coordenadas privadas da lavoura). Cache temporário de 30 min no aparelho.",
    }),
    muniPicker,
    el("div", { className: "actions-row mt-md" }, [btnForecast]),
    forecastBox,
  ]);

  const runCompute = () => {
    clear(resultBox);
    try {
      const piiErr = guardFormTextInputs(form);
      if (piiErr) return showPiiError(resultBox, piiErr);
      const fd = new FormData(form);
      const valOrNull = (key) => {
        const raw = String(fd.get(key) ?? "").trim();
        return raw || null;
      };
      const payload = {
        temperatura_c: valOrNull("temperatura_c"),
        umidade_relativa_pct: valOrNull("umidade_relativa_pct"),
        vento_kmh: valOrNull("vento_kmh"),
        precipitacao_mm_h: valOrNull("precipitacao_mm_h") ?? "0",
        code_muni: pickedMuni ? String(pickedMuni.code_muni) : null,
      };
      const res = calcularDeltaTClima(payload, appState.params, appState.version);
      const meta = DT_BADGE[res.classificacao] || DT_BADGE.atencao;
      const card = el("div", { className: "panel mt-md" }, [
        el("div", { className: "panel-header" }, [
          el("h3", { text: "Resultado — Leitura manual (offline)" }),
          el("span", { className: meta.cls, text: `${meta.label} · Base ${res.versao_parametros}` }),
        ]),
        el("div", { className: "kpi-grid mt-sm" }, [
          makeKpi(
            "Classificação educativa",
            meta.label,
            res.fora_faixa_stull ? "Fora da faixa ótima de Stull (2011)" : "Faixa operacional educativa",
            res.classificacao === "ideal",
          ),
          makeKpi("Delta-T (T − Tw)", `${fmtBr(res.delta_t_c)} °C`, `Bulbo úmido (Tw): ${fmtBr(res.temperatura_bulbo_umido_c)} °C`),
          makeKpi("Temperatura / Umidade", `${fmtBr(res.temperatura_c)} °C`, `Umidade relativa ${fmtBr(res.umidade_relativa_pct)}%`),
          makeKpi("Vento / Chuva", `${fmtBr(res.vento_kmh)} km/h`, `Chuva ${fmtBr(res.precipitacao_mm_h)} mm/h`),
        ]),
        el("h4", { className: "mt-md", text: "Motivos da classificação" }),
        el(
          "ul",
          { className: "mt-sm" },
          res.motivos.map((m) => el("li", { text: m })),
        ),
        el("p", { className: "small-muted mt-sm", text: `Referência psicrométrica: ${res.referencia_stull}` }),
      ]);
      const alertsEl = makeAlertsList(res.alertas);
      if (alertsEl) card.appendChild(alertsEl);
      card.appendChild(el("p", { className: "small-muted mt-sm", text: res.aviso_legal }));
      const cits = makeCitationsBlock(res.citacoes);
      if (cits) card.appendChild(cits);
      resultBox.appendChild(card);
    } catch (err) {
      showFormError(resultBox, err);
    }
  };

  btnForecast.addEventListener("click", async () => {
    clear(forecastBox);
    if (!pickedMuni) {
      forecastBox.appendChild(
        el("div", { className: "alert-box is-warn mt-sm", role: "alert" }, [
          "Selecione um município IBGE acima antes de consultar a previsão 72h.",
        ]),
      );
      return;
    }
    btnForecast.disabled = true;
    const origText = btnForecast.textContent;
    btnForecast.textContent = "Consultando Open-Meteo…";
    try {
      const out = await fetchOpenMeteoDeltaT72h(pickedMuni, appState.params, appState.version);
      const serie = out.serie;
      const cacheLabel = out.from_cache ? "Cache local (30 min)" : "Open-Meteo ao vivo";
      const summary = el("div", { className: "panel mt-md" }, [
        el("div", { className: "panel-header" }, [
          el("h4", { text: `Previsão ${serie.total_horas}h — ${out.municipio_nome}/${out.municipio_uf} (${out.code_muni})` }),
          el("span", { className: "badge badge-info", text: cacheLabel }),
        ]),
        el("div", { className: "kpi-grid mt-sm" }, [
          makeKpi("Horas em Ideal", `${serie.horas_ideais} h`, `de ${serie.total_horas} h analisadas`, true),
          makeKpi("Horas em Atenção", `${serie.horas_atencao} h`, "Exige cuidado redobrado"),
          makeKpi("Horas em Evitar", `${serie.horas_evitar} h`, "Risco de deriva, evaporação ou chuva"),
        ]),
        el("p", { className: "mt-sm" }, [
          el("strong", { text: "Melhor janela consecutiva Ideal: " }),
          serie.melhor_janela_resumo,
        ]),
      ]);

      const tbody = el("tbody");
      for (const h of serie.horas) {
        const meta = DT_BADGE[h.classificacao] || DT_BADGE.atencao;
        tbody.appendChild(
          el("tr", { className: meta.rowCls }, [
            el("td", { text: fmtHoraBr(h.time) }),
            el("td", {}, [el("span", { className: meta.cls, text: meta.label })]),
            el("td", { text: `${fmtBr(h.delta_t_c)} °C` }),
            el("td", { text: `${fmtBr(h.temperatura_c)} °C` }),
            el("td", { text: `${fmtBr(h.umidade_relativa_pct)}%` }),
            el("td", { text: `${fmtBr(h.vento_kmh)} km/h` }),
            el("td", { text: `${fmtBr(h.precipitacao_mm_h)} mm/h` }),
            el("td", { className: "small-muted", text: h.motivos.join("; ") }),
          ]),
        );
      }
      summary.appendChild(
        el("div", { className: "table-wrap mt-sm" }, [
          el("table", { className: "data-table" }, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", { text: "Horário (BRT)" }),
                el("th", { text: "Status" }),
                el("th", { text: "Delta-T" }),
                el("th", { text: "Temp." }),
                el("th", { text: "Umidade" }),
                el("th", { text: "Vento" }),
                el("th", { text: "Chuva" }),
                el("th", { text: "Motivos" }),
              ]),
            ]),
            tbody,
          ]),
        ]),
      );
      const alertsEl = makeAlertsList(serie.alertas);
      if (alertsEl) summary.appendChild(alertsEl);
      summary.appendChild(el("p", { className: "small-muted mt-sm", text: AVISO_LEGAL_DELTA_T_CLIMA }));
      forecastBox.appendChild(summary);
    } catch (err) {
      forecastBox.appendChild(
        el("div", { className: "alert-box is-warn mt-sm", role: "alert" }, [
          el("strong", { text: "Previsão online indisponível: " }),
          `${String(err?.message || err)} Use normalmente a calculadora manual offline acima.`,
        ]),
      );
    } finally {
      btnForecast.disabled = false;
      btnForecast.textContent = origText;
    }
  });

  const modeOfflineBtn = el("button", {
    type: "button",
    className: "mode-toggle-btn",
    "aria-pressed": "true",
    text: "Leitura manual (100% offline)",
  });
  const modeOnlineBtn = el("button", {
    type: "button",
    className: "mode-toggle-btn",
    "aria-pressed": "false",
    text: "Previsão 72h no município (opcional)",
  });
  const modeBar = el("div", { className: "mode-toggle", role: "group", "aria-label": "Modo de consulta Delta-T" }, [
    modeOfflineBtn,
    modeOnlineBtn,
  ]);
  onlineCard.classList.add("is-hidden");

  const setDeltaMode = (isOnline) => {
    modeOfflineBtn.setAttribute("aria-pressed", isOnline ? "false" : "true");
    modeOnlineBtn.setAttribute("aria-pressed", isOnline ? "true" : "false");
    form.classList.toggle("is-hidden", isOnline);
    onlineCard.classList.toggle("is-hidden", !isOnline);
    resultBox.classList.toggle("is-hidden", isOnline);
    forecastBox.classList.toggle("is-hidden", !isOnline);
  };
  modeOfflineBtn.addEventListener("click", () => setDeltaMode(false));
  modeOnlineBtn.addEventListener("click", () => setDeltaMode(true));

  const combinedResult = el("div", { className: "result-area" }, [resultBox, forecastBox]);
  const enhanced = wrapReactivePanel({
    slug: "delta-t-clima",
    title: "Janela de Pulverização Delta-T 72h",
    resultTitle: "Classificação Delta-T",
    badgeText: "Sem receituário (Lei 14.785)",
    form,
    resultBox: combinedResult,
    legalNotice: AVISO_LEGAL_DELTA_T_CLIMA,
    onTriggerCompute: runCompute,
  });
  enhanced.formCol.prepend(modeBar);
  enhanced.formCol.appendChild(onlineCard);
  return enhanced.section;
}

function syncSessionBar() {
  const host = document.getElementById("session-sync-bar");
  if (!host || !appState.sessionStore) return;
  renderSessionSyncBar(host, appState.sessionStore, {
    muniLookup: (code) => {
      const m = appState.munis?.byCode.get(Number(code));
      return m ? `${m.name}/${m.uf}` : code;
    },
    onClear: () => {
      syncSessionBar();
      if (appState.activeTab !== "hub") {
        switchTab(appState.activeTab, { updateUrl: false });
      }
    },
  });
}

function populateQuickToolSelect() {
  const select = document.getElementById("quick-tool-select");
  if (!select) return;
  clear(select);
  for (const cat of HUB_CATEGORIES) {
    const group = el("optgroup", { label: cat.title });
    for (const tool of HUB_TOOLS.filter((t) => t.category === cat.id)) {
      group.appendChild(el("option", { value: tool.slug, text: tool.shortTitle }));
    }
    select.appendChild(group);
  }
  select.addEventListener("change", () => {
    if (select.value) switchTab(select.value);
  });
}

function renderHubView() {
  const hubHost = document.getElementById("hub-view");
  if (!hubHost) return;
  clear(hubHost);

  const searchInput = el("input", {
    type: "search",
    id: "hub-search-input",
    className: "hub-search-input",
    placeholder: "Buscar calculadora ou assunto (ex.: FUNRURAL, ZARC, balança, calagem, INSS)...",
    "aria-label": "Buscar calculadora rural",
    "aria-keyshortcuts": "/",
    value: appState.hubFilters.query,
  });

  const trackRow = el(
    "div",
    { className: "hub-track-row", role: "group", "aria-label": "Destacar ferramentas por perfil" },
    [
      el("span", { className: "track-label", text: "Destacar perfil:" }),
      ...[
        { id: "auto", label: "Todas" },
        { id: "familiar", label: "Agricultura Familiar" },
        { id: "medio_empresarial", label: "Médio / Empresarial" },
        { id: "tecnico", label: "Técnico (ATER / Contador)" },
      ].map((tr) =>
        el("button", {
          type: "button",
          className: "hub-pill-btn track-btn",
          "data-track": tr.id,
          "aria-pressed": appState.track === tr.id ? "true" : "false",
          text: tr.label,
          onClick: () => {
            appState.track = tr.id;
            renderHubResults();
          },
        }),
      ),
    ],
  );

  const catRow = el("div", { className: "hub-cat-pills", role: "group", "aria-label": "Filtrar por categoria" });
  const triageHost = el("section", {
    className: "hub-triage-block",
    id: "hub-triage",
    "aria-label": "Triagem rápida por situação",
  });
  const resultsHost = el("div", { id: "hub-results-host", "aria-live": "polite" });

  const renderControls = () => {
    clear(catRow);
    catRow.appendChild(
      el("button", {
        type: "button",
        className: "hub-pill-btn",
        "aria-pressed": !appState.hubFilters.category ? "true" : "false",
        text: `Todas (${HUB_TOOLS.length})`,
        onClick: () => {
          appState.hubFilters.category = "";
          appState.hubFilters.triageId = "";
          renderHubResults();
        },
      }),
    );
    for (const cat of HUB_CATEGORIES) {
      const count = HUB_TOOLS.filter((t) => t.category === cat.id).length;
      catRow.appendChild(
        el("button", {
          type: "button",
          className: "hub-pill-btn",
          "aria-pressed": appState.hubFilters.category === cat.id ? "true" : "false",
          text: `${cat.shortTitle} (${count})`,
          onClick: () => {
            appState.hubFilters.category = appState.hubFilters.category === cat.id ? "" : cat.id;
            appState.hubFilters.triageId = "";
            renderHubResults();
          },
        }),
      );
    }

    for (const btn of trackRow.querySelectorAll(".track-btn[data-track]")) {
      btn.setAttribute("aria-pressed", btn.dataset.track === appState.track ? "true" : "false");
    }

    clear(triageHost);
    triageHost.appendChild(el("h3", { className: "hub-triage-title", text: "Qual é a sua necessidade agora?" }));
    triageHost.appendChild(
      el(
        "div",
        { className: "hub-triage-grid" },
        HUB_TRIAGE_SHORTCUTS.map((item) =>
          el(
            "button",
            {
              type: "button",
              className: "triage-card",
              "aria-pressed": appState.hubFilters.triageId === item.id ? "true" : "false",
              onClick: () => {
                const togglingOff = appState.hubFilters.triageId === item.id;
                appState.hubFilters.triageId = togglingOff ? "" : item.id;
                appState.hubFilters.category = "";
                if (!togglingOff && item.filterTrack) {
                  appState.track = item.filterTrack;
                }
                renderHubResults();
              },
            },
            [
              el("span", { className: "triage-card-title", text: item.title }),
              el("span", { className: "triage-card-sub", text: item.subtitle }),
            ],
          ),
        ),
      ),
    );
  };

  const renderHubResults = () => {
    renderControls();
    clear(resultsHost);
    const filtered = filterHubTools(HUB_TOOLS, {
      query: appState.hubFilters.query,
      category: appState.hubFilters.category,
      triageId: appState.hubFilters.triageId,
      track: appState.track,
    });

    if (filtered.length === 0) {
      resultsHost.appendChild(
        el("div", { className: "panel mt-sm" }, [
          el("p", { text: "Nenhuma ferramenta encontrada para essa busca." }),
          el("button", {
            type: "button",
            className: "btn-secondary",
            text: "Limpar filtros",
            onClick: () => {
              appState.hubFilters = { query: "", category: "", triageId: "" };
              searchInput.value = "";
              renderHubResults();
            },
          }),
        ]),
      );
      return;
    }

    for (const cat of HUB_CATEGORIES) {
      const catTools = filtered.filter((t) => t.category === cat.id);
      if (catTools.length === 0) continue;
      resultsHost.appendChild(
        el("section", { className: "hub-section", "aria-label": cat.title }, [
          el("div", { className: "hub-section-head" }, [
            el("h3", { text: `${cat.title} (${catTools.length})` }),
            el("p", { className: "hub-section-desc", text: cat.description }),
          ]),
          el(
            "div",
            { className: "hub-grid" },
            catTools.map((tool) => {
              const cardCls = [
                "hub-card",
                tool.featured ? "is-featured" : "",
                tool.recommendedForTrack ? "is-recommended" : "",
              ]
                .filter(Boolean)
                .join(" ");
              const href = tool.fallbackPanel
                ? new URL(`${tool.fallbackPanel}/#${tool.slug}`, APP_ROOT_URL).href
                : new URL(`${tool.slug}/`, APP_ROOT_URL).href;
              return el(
                "a",
                {
                  className: cardCls,
                  href,
                  onClick: (ev) => {
                    ev.preventDefault();
                    switchTab(tool.slug);
                  },
                },
                [
                  el("div", {}, [
                    el("div", { className: "hub-card-top" }, [
                      el("span", { className: "hub-card-title", text: tool.title }),
                    ]),
                    el("p", { className: "hub-card-summary mt-sm", text: tool.summary }),
                  ]),
                  el("div", { className: "hub-card-meta" }, [
                    tool.badge ? el("span", { className: "badge", text: tool.badge }) : null,
                    tool.recommendedForTrack
                      ? el("span", { className: "badge badge-info", text: "Recomendado" })
                      : null,
                  ]),
                ],
              );
            }),
          ),
        ]),
      );
    }
  };

  searchInput.addEventListener("input", () => {
    appState.hubFilters.query = searchInput.value;
    renderHubResults();
  });

  hubHost.appendChild(
    el("div", { className: "hub-search-panel" }, [
      el("div", { className: "hub-search-row" }, [searchInput]),
      trackRow,
      catRow,
    ]),
  );
  hubHost.appendChild(triageHost);
  hubHost.appendChild(resultsHost);

  renderHubResults();
  searchInput.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && searchInput.value.length > 0) {
      ev.preventDefault();
      searchInput.value = "";
      appState.hubFilters.query = "";
      renderHubResults();
    }
  });
}

function buildToolPanelBySlug(slug) {
  const target =
    DIRECT_SPLIT_PANELS.has(slug) || VALID_TABS.includes(slug) ? slug : SPLIT_FALLBACK_PANELS[slug] || "raio-x";
  if (target === "raio-x") return buildPanelRaioX();
  if (target === "zarc") return buildPanelZarc();
  if (target === "funrural") return buildPanelFunrural();
  if (target === "reforma-rural") return buildPanelReforma();
  if (target === "credito-safra") return buildPanelCredito();
  if (target === "garantia-safra") return buildPanelGarantiaSafra();
  if (target === "terra-itr") return buildPanelTerra();
  if (target === "irpf-lcdpr") return buildPanelIrpfLcdpr();
  if (target === "calendario-campo") return buildPanelCalendarioCampo();
  if (target === "segurado-especial") return buildPanelSeguradoEspecial();
  if (target === "trabalho-rural") return buildPanelTrabalhoRural();
  if (target === "compras-publicas") return buildPanelComprasPublicas();
  if (target === "pgpm-pgpaf") return buildPanelPgpmPgpaf();
  if (target === "contratos-agrarios") return buildPanelContratosAgrarios();
  if (target === "pf-vs-pj-rural") return buildPanelPfVsPjRural();
  if (target === "renegociacao-credito") return buildPanelRenegociacaoCredito();
  if (target === "romaneio-graos") return buildPanelRomaneioGraos();
  if (target === "pecuaria") return buildPanelPecuaria();
  if (target === "boi-gordo") return buildPanelBoiGordo();
  if (target === "pecuaria-leite") return buildPanelPecuariaLeite();
  if (target === "campo-util") return buildPanelCampoUtil();
  if (target === "calagem") return buildPanelCalagem();
  if (target === "semeadura") return buildPanelSemeadura();
  if (target === "calibracao-pulverizador") return buildPanelCalibracaoPulverizador();
  if (target === "medidas-agrarias") return buildPanelMedidasAgrarias();
  if (target === "energia-irrigacao") return buildPanelEnergiaIrrigacao();
  if (target === "delta-t-clima") return buildPanelDeltaTClima();
  return buildPanelRaioX();
}

/**
 * Renderiza bloco discreto de portais irmãos contextuais abaixo da calculadora ativa.
 * @param {string} slug
 * @returns {HTMLElement | null}
 */
function renderCompanionLinksBlock(slug) {
  const muniCode = appState.selectedMuni?.code_muni ?? null;
  const links = getCompanionEcosystemLinks(slug, { muniCode });
  if (!links.length) return null;
  const portals = [...new Set(links.map((l) => l.portal))];
  const heading =
    portals.length > 1
      ? `Ferramentas complementares nos portais irmãos (${portals.join(", ")})`
      : `Ferramentas complementares no portal irmão (${portals[0]})`;
  return el(
    "aside",
    {
      className: "card mt-md no-print",
      "aria-label": "Ferramentas complementares do Ecossistema Aberto BR",
    },
    [
      el("h3", { className: "section-subhead", text: heading }),
      el(
        "ul",
        { className: "compact-list mt-xs" },
        links.map((item) =>
          el("li", {}, [
            el("a", { href: item.url, text: `${item.title} →` }),
            el("span", { className: "small-muted", text: ` — ${item.subtitle}` }),
          ]),
        ),
      ),
    ],
  );
}

function switchTab(tabId, { mode = "", updateUrl = true } = {}) {
  const isHub = tabId === "hub";
  const toolSpec = isHub ? null : HUB_TOOLS.find((t) => t.slug === tabId) || null;
  const resolvedSlug = isHub
    ? "hub"
    : toolSpec
      ? toolSpec.slug
      : VALID_TABS.includes(tabId)
        ? tabId
        : "hub";

  appState.activeTab = resolvedSlug;
  appState.activeMode = mode || "";

  const hubHost = document.getElementById("hub-view");
  const panelsHost = document.getElementById("app-panels");
  const activeBar = document.getElementById("active-tool-bar");
  const heroTitle = document.getElementById("hero-title");
  const heroDesc = document.getElementById("hero-description");
  const quickSelect = document.getElementById("quick-tool-select");

  document.body.classList.toggle("is-tool-mode", resolvedSlug !== "hub");
  const cmdTriggerBtn = document.getElementById("btn-cmd-palette");
  cmdTriggerBtn?.setAttribute(
    "aria-keyshortcuts",
    resolvedSlug === "hub" ? "Control+K Meta+K" : "Control+K Meta+K /",
  );

  if (resolvedSlug === "hub") {
    if (activeBar) activeBar.classList.add("is-hidden");
    if (hubHost) {
      hubHost.classList.remove("is-hidden");
      renderHubView();
    }
    if (panelsHost) clear(panelsHost);
    if (heroTitle) heroTitle.textContent = "Calculadoras gratuitas e offline para o produtor rural";
    if (heroDesc) {
      heroDesc.textContent =
        "26 ferramentas organizadas por assunto para agricultura familiar, médio produtor, extensão rural (ATER) e contadores do campo — tudo roda no seu aparelho, sem cadastro e sem enviar dados pessoais.";
    }
    document.title = "campo-br — 26 Calculadoras Rurais Gratuitas e Offline";
    if (updateUrl && window.history?.pushState) {
      try {
        window.history.pushState({ tab: "hub" }, "", APP_ROOT_URL.href);
      } catch {
        // Ignore history restrictions under file://
      }
    }
    if (updateUrl && typeof window.scrollTo === "function") {
      window.scrollTo({ top: 0, behavior: "instant" });
    }
    syncSessionBar();
    return;
  }

  if (activeBar) activeBar.classList.remove("is-hidden");
  if (hubHost) hubHost.classList.add("is-hidden");
  if (quickSelect) quickSelect.value = resolvedSlug;
  if (toolSpec) {
    if (heroTitle) heroTitle.textContent = toolSpec.title;
    if (heroDesc) heroDesc.textContent = toolSpec.summary;
    document.title = `${toolSpec.title} — campo-br`;
  }

  if (panelsHost) {
    clear(panelsHost);
    panelsHost.appendChild(buildToolPanelBySlug(resolvedSlug));
    const companionBlock = renderCompanionLinksBlock(resolvedSlug);
    if (companionBlock) panelsHost.appendChild(companionBlock);
  }

  if (updateUrl && window.history?.pushState && VALID_TABS.includes(resolvedSlug)) {
    try {
      const nextUrl = new URL(`${resolvedSlug}/`, APP_ROOT_URL).href;
      if (window.location.href.split("#")[0] !== nextUrl) {
        window.history.pushState({ tab: resolvedSlug }, "", nextUrl);
      }
    } catch {
      // Ignore history restrictions under file://
    }
  }
  if (updateUrl && typeof window.scrollTo === "function") {
    window.scrollTo({ top: 0, behavior: "instant" });
  }
  syncSessionBar();
}

function syncTrackButtons() {
  for (const b of document.querySelectorAll(".track-btn[data-track]")) {
    b.classList.toggle("is-active", b.dataset.track === appState.track);
    b.setAttribute("aria-pressed", b.dataset.track === appState.track ? "true" : "false");
  }
}

function applyHashState(hashStr, currentTab = "hub") {
  try {
    const decoded = decodeToolShareHash(hashStr);
    if (!decoded) return null;
    if (decoded.format === "raio-x-legacy") {
      const parsed = decoded.params;
      if (parsed.m && appState.munis) {
        const m = appState.munis.byCode.get(Number(parsed.m));
        if (m) {
          appState.selectedMuni = m;
          appState.sessionStore.setMany({ municipio_ibge: String(m.code_muni), uf: String(m.uf) });
        }
      }
      if (parsed.t && ["auto", "familiar", "medio_empresarial", "tecnico"].includes(parsed.t)) {
        appState.track = parsed.t;
        syncTrackButtons();
      }
      if (parsed.v && ["2026-12", "2027-01"].includes(parsed.v)) {
        appState.version = parsed.v;
      }
      const targetSlug = currentTab && currentTab !== "hub" ? currentTab : "raio-x";
      appState.pendingShareState = { format: "raio-x-legacy", slug: targetSlug, params: parsed };
      return targetSlug;
    }
    if (decoded.format === "ecobr-v1") {
      const codeMuni = String(decoded.fields?.code_muni || "").trim();
      if (/^\d{7}$/.test(codeMuni) && appState.munis) {
        const m = appState.munis.byCode.get(Number(codeMuni));
        if (m) {
          appState.selectedMuni = m;
          appState.sessionStore.setMany({ municipio_ibge: String(m.code_muni), uf: String(m.uf) });
        }
      }
      appState.pendingShareState = decoded;
      return decoded.slug || null;
    }
  } catch (err) {
    console.warn("Parâmetros #s= ignorados:", err?.message || err);
  }
  return null;
}

async function setupEcoShell() {
  const microHost = document.getElementById("eco-microbar-host");
  // A Micro-Bar é renderizada estaticamente no HTML (como nos demais portais) para
  // aparecer já no primeiro paint; o JS apenas liga os botões de preferência.
  const hasStaticMicroBar = Boolean(microHost?.querySelector(".eco-microbar-nav"));
  const utilsEl = hasStaticMicroBar
    ? microHost.querySelector(".eco-microbar-utils")
    : el("div", { className: "eco-microbar-utils" });

  const fontDecBtn =
    document.getElementById("btn-font-dec") ||
    el("button", { type: "button", className: "eco-util-btn", "aria-label": "Diminuir fonte", text: "A−" });
  const fontResetBtn =
    document.getElementById("btn-font-reset") ||
    el("button", { type: "button", className: "eco-util-btn", "aria-label": "Fonte padrão", text: "A" });
  const fontIncBtn =
    document.getElementById("btn-font-inc") ||
    el("button", { type: "button", className: "eco-util-btn", "aria-label": "Aumentar fonte", text: "A+" });
  const themeBtn =
    document.getElementById("btn-theme-toggle") ||
    el("button", {
      type: "button",
      className: "eco-util-btn",
      "aria-label": "Alternar tema claro, escuro ou automático",
      text: "Tema: Auto",
    });

  if (!hasStaticMicroBar) {
    utilsEl.appendChild(fontDecBtn);
    utilsEl.appendChild(fontResetBtn);
    utilsEl.appendChild(fontIncBtn);
    utilsEl.appendChild(themeBtn);
  }

  initEcoPrefs({
    cycle: "tri",
    themeButton: themeBtn,
    fontDecBtn,
    fontResetBtn,
    fontIncBtn,
    doc: document,
    win: window,
  });

  if (hasStaticMicroBar) {
    document.getElementById("eco-pill-current")?.setAttribute("href", APP_ROOT_URL.href);
  } else if (microHost) {
    let registry = null;
    try {
      const resp = await fetch(new URL("vendor/ecobr/ecosystem.json", APP_ROOT_URL).href);
      if (resp.ok) registry = await resp.json();
    } catch {
      registry = null;
    }
    renderEcoMicroBar(microHost, {
      currentSiteId: "campo",
      currentSiteHref: APP_ROOT_URL.href,
      registry: registry || { sites: [{ id: "campo", navLabel: "Campo", url: APP_ROOT_URL.href }] },
      includeDevLink: true,
      utilsEl,
      doc: document,
    });
  }

  const cmdTrigger = document.getElementById("btn-cmd-palette");
  cmdTrigger?.setAttribute(
    "aria-keyshortcuts",
    appState.activeTab === "hub" ? "Control+K Meta+K" : "Control+K Meta+K /",
  );
  const paletteCtrl = createCommandPalette({
    items: buildCommandPaletteItems(HUB_TOOLS, HUB_CATEGORIES),
    onSelect: (item) => {
      if (item?.id) switchTab(item.id);
    },
    placeholder: "Buscar ferramenta rural (ex.: FUNRURAL, ZARC, balança, calagem)...",
    triggerEl: cmdTrigger,
    shortcut: true,
    doc: document,
    win: window,
  });

  if (typeof appState.keyboardShortcutsCleanup === "function") {
    appState.keyboardShortcutsCleanup();
  }
  appState.keyboardShortcutsCleanup = bindCampoKeyboardShortcuts({
    doc: document,
    win: window,
    getActiveTab: () => appState.activeTab,
    focusHubSearch: () => {
      const input =
        document.getElementById("hub-search-input") || document.getElementById("hub-search");
      input?.focus?.();
    },
    openCommandPalette: () => {
      if (typeof paletteCtrl?.open === "function") {
        paletteCtrl.open();
      } else {
        cmdTrigger?.click?.();
      }
    },
    closePopovers: () => closeCampoPopovers(document),
  });
}

function normalizeRootRelativeLinks() {
  const resolveFromRoot = (raw) => {
    if (!raw || /^(?:https?:|mailto:|tel:|#|data:)/i.test(raw)) return null;
    const stripped = raw.replace(/^(?:\.\.\/|\.\/)+/, "");
    return new URL(stripped, APP_ROOT_URL).href;
  };

  for (const link of document.querySelectorAll('head link[rel="icon"], head link[rel="manifest"]')) {
    const fixed = resolveFromRoot(link.getAttribute("href"));
    if (fixed) link.setAttribute("href", fixed);
  }

  for (const img of document.querySelectorAll("img.brand-mark")) {
    const fixed = resolveFromRoot(img.getAttribute("src"));
    if (fixed) img.setAttribute("src", fixed);
  }

  const brandLink = document.getElementById("brand-home-link");
  if (brandLink) {
    brandLink.setAttribute("href", APP_ROOT_URL.href);
  }

  for (const a of document.querySelectorAll(
    ".tool-directory-list a[href], .eco-footer-links a[href], .footer-links a[href]",
  )) {
    const rawHref = a.getAttribute("href") || "";
    const fixed = resolveFromRoot(rawHref);
    if (!fixed) continue;
    a.setAttribute("href", fixed);
    const slugMatch = rawHref.replace(/^(?:\.\.\/|\.\/)+/, "").replace(/\/$/, "");
    const targetSlug = a.getAttribute("data-tool") || slugMatch;
    if (targetSlug && VALID_TABS.includes(targetSlug)) {
      a.addEventListener("click", (ev) => {
        if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
        ev.preventDefault();
        switchTab(targetSlug);
      });
    } else if (slugMatch === "" && a.getAttribute("aria-current") === "page") {
      a.addEventListener("click", (ev) => {
        if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
        ev.preventDefault();
        switchTab("hub");
      });
    }
  }
}

function setupHeaderControls() {
  normalizeRootRelativeLinks();
  const statusPill = document.getElementById("offline-status");
  function syncOnline() {
    if (!statusPill) return;
    const online = navigator.onLine !== false;
    statusPill.textContent = online ? "Offline-first pronto" : "Modo offline";
    statusPill.classList.toggle("is-offline", !online);
  }
  window.addEventListener("online", syncOnline);
  window.addEventListener("offline", syncOnline);
  syncOnline();

  const brandLink = document.getElementById("brand-home-link");
  if (brandLink) {
    brandLink.addEventListener("click", (ev) => {
      ev.preventDefault();
      switchTab("hub");
    });
  }

  const backBtn = document.getElementById("btn-back-hub");
  if (backBtn) {
    backBtn.addEventListener("click", () => switchTab("hub"));
  }

  const jumpBtn = document.getElementById("btn-jump-result");
  if (jumpBtn) {
    jumpBtn.addEventListener("click", () => {
      const target =
        document.querySelector("#app-panels .result-sheet") ||
        document.querySelector("#app-panels .result-area") ||
        document.getElementById("app-panels");
      if (target && typeof target.scrollIntoView === "function") {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  }

  populateQuickToolSelect();
  appState.sessionStore.subscribe(() => syncSessionBar());
}

async function registerServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  try {
    await navigator.serviceWorker.register(new URL("sw.js", APP_ROOT_URL).href);
  } catch {
    // Registro SW pode falhar em ambientes sem HTTPS (file://); degrada graciosamente.
  }
}

async function boot() {
  setupHeaderControls();
  void setupEcoShell();

  const initialTab = document.body.dataset.initialTab || "hub";
  const disclaimerEl = document.getElementById("footer-disclaimer-text");
  if (disclaimerEl) disclaimerEl.textContent = AVISO_LEGAL_CAMPO;

  const panelsHost = document.getElementById("app-panels");
  if (panelsHost && initialTab !== "hub") {
    clear(panelsHost);
    panelsHost.appendChild(
      el("div", { className: "panel" }, [el("p", { text: "Carregando parâmetros e base municipal offline..." })]),
    );
  }

  try {
    const [params, munis] = await Promise.all([loadParamsPayload(), loadMunicipiosCatalog()]);
    appState.params = params;
    appState.munis = munis;
    appState.selectedMuni = munis.byCode.get(5107925) || munis.all[0]; // Sorriso/MT padrão

    let targetTab = initialTab;
    let targetMode = "";
    if (window.location.hash) {
      const shareSlug = applyHashState(window.location.hash, initialTab);
      if (shareSlug) {
        targetTab = shareSlug;
      } else {
        const resolved = resolveLegacyHash(window.location.hash);
        if (resolved) {
          targetTab = resolved.slug;
          targetMode = resolved.mode || "";
          if (resolved.hubCategory && resolved.slug === "campo-util" && initialTab === "hub") {
            appState.hubFilters.category = resolved.hubCategory;
            targetTab = "hub";
          }
        }
      }
    }

    switchTab(targetTab, { mode: targetMode, updateUrl: false });

    window.addEventListener("hashchange", () => {
      const shareSlug = applyHashState(window.location.hash, appState.activeTab);
      if (shareSlug) {
        switchTab(shareSlug, { updateUrl: false });
        return;
      }
      const resolved = resolveLegacyHash(window.location.hash);
      if (resolved) {
        switchTab(resolved.slug, { mode: resolved.mode || "", updateUrl: false });
      }
    });

    window.addEventListener("popstate", (ev) => {
      const tabFromState = ev.state?.tab;
      if (tabFromState) {
        switchTab(tabFromState, { updateUrl: false });
      }
    });

    registerCampoWebMcpTools(params, munis).catch(() => {});
  } catch (err) {
    if (panelsHost) {
      clear(panelsHost);
      panelsHost.appendChild(
        el("div", { className: "alert-box is-error", role: "alert" }, [
          el("strong", { text: "Falha ao inicializar dados offline: " }),
          String(err?.message || err),
        ]),
      );
    }
  }

  registerServiceWorker();
}

boot();
