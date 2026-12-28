/**
 * Helpers reutilizáveis para integrar painéis ao Shell Reativo Padronizado (.split-grid),
 * hidratação completa de #s= (Raio-X v1/v2 e ecobr-v1), sessão anônima em memória e report-core.js.
 */

import {
  bindConditionalFields,
  createReactiveController,
  mountSplitGrid,
  pulseJumpResultButton,
} from "./reactive-shell.js";
import {
  encodeToolShareUrl,
  mountCampoReportToolbar,
} from "./session-share.js";

const SAFE_FIELD_NAME_RE = /^[a-zA-Z0-9_-]+$/;

/**
 * Mapeia parâmetros compactos legados do Raio-X (#s=m=...&a=...&r=...) para os nomes
 * de campos reais do formulário de destino (Raio-X ou módulos linkados pelos alertas),
 * garantindo hidratação completa em todos os slugs suportados.
 * @param {Record<string, string> | null | undefined} params
 * @param {string} [slug]
 * @returns {Record<string, string | boolean>}
 */
export function mapLegacyRaioXParamsToFormFields(params, slug = "raio-x") {
  if (!params || typeof params !== "object") return {};
  /** @type {Record<string, string | boolean>} */
  const out = {};
  const target = String(slug || "raio-x").trim();

  if (target === "funrural") {
    if (params.pf) out.perfil = String(params.pf);
    if (params.yr) out.ano_referencia = String(params.yr);
    if (params.r) out.receita_bruta_anual_brl = String(params.r);
    if (params.f) out.folha_salarial_anual_brl = String(params.f);
    return out;
  }

  if (target === "reforma-rural") {
    if (params.tp) out.tipo_pessoa = String(params.tp);
    if (params.r) out.receita_bruta_anual_brl = String(params.r);
    return out;
  }

  if (target === "terra-itr") {
    if (params.a) out.area_total_ha = String(params.a);
    return out;
  }

  if (target === "zarc") {
    if (params.c) out.cultura = String(params.c);
    if (params.s) out.solo = String(params.s);
    return out;
  }

  if (target === "credito-safra" || target === "garantia-safra") {
    if (params.a) out.area_total_ha = String(params.a);
    if (params.r) out.renda_bruta_anual_brl = String(params.r);
    if (params.pr) out.pct_renda_agropecuaria = String(params.pr);
    if (params.cfv !== undefined) out.possui_caf_ativo = params.cfv === "1";
    if (params.crv !== undefined) out.possui_car_validado = params.crv === "1";
    return out;
  }

  // Padrão: formulário real de /raio-x/
  if (params.a) out.area_total_ha = String(params.a);
  if (params.r) out.receita_bruta_anual_brl = String(params.r);
  if (params.pr) out.percentual_renda_agropecuaria_pct = String(params.pr);
  if (params.f) out.folha_salarial_anual_brl = String(params.f);
  if (params.tp === "pj" || params.pf === "pj_rural") {
    out.perfil_produtor = "pj_rural";
  } else if (params.cfv === "1" || params.pf === "segurado_especial") {
    out.perfil_produtor = "pf_familiar_caf";
  } else if (params.pf === "pf_contribuinte_individual" || params.tp === "pf") {
    out.perfil_produtor = "pf_produtor";
  }
  if (params.c) out.cultura_principal = String(params.c);
  if (params.s) out.solo = String(params.s);
  return out;
}

/**
 * Aplica um mapa de valores (`name -> valor`) aos controles de um formulário sem lançar erros.
 * @param {HTMLFormElement} form
 * @param {Record<string, string | boolean>} fields
 */
export function applyFieldsToForm(form, fields) {
  if (!form || !fields) return 0;
  let applied = 0;
  for (const [name, value] of Object.entries(fields)) {
    if (!SAFE_FIELD_NAME_RE.test(name)) continue;
    if (value === null || value === undefined || value === "") continue;
    const ctrl = form.querySelector(`[name="${name}"]`);
    if (!ctrl) continue;
    const type = String(ctrl.type || "").toLowerCase();
    if (type === "checkbox") {
      ctrl.checked = value === true || value === "true" || value === "1" || value === "on";
      applied += 1;
    } else if ("value" in ctrl) {
      ctrl.value = String(value);
      applied += 1;
    }
  }
  return applied;
}

/**
 * Coleta os campos preenchidos de um formulário para serialização segura em `#s=`.
 * @param {HTMLFormElement} form
 * @returns {Record<string, string>}
 */
export function collectFormShareFields(form) {
  /** @type {Record<string, string>} */
  const fields = {};
  if (!form || typeof form.querySelectorAll !== "function") return fields;
  const controls = form.querySelectorAll("input[name], select[name], textarea[name]");
  for (const ctrl of controls) {
    if (ctrl.disabled) continue;
    const name = ctrl.getAttribute("name");
    if (!name) continue;
    const type = String(ctrl.type || "").toLowerCase();
    if (type === "checkbox") {
      fields[name] = ctrl.checked ? "1" : "0";
    } else if (type === "radio") {
      if (ctrl.checked) fields[name] = String(ctrl.value || "");
    } else {
      const val = String(ctrl.value ?? "").trim();
      if (val) fields[name] = val;
    }
  }
  return fields;
}

/**
 * Envelopa um painel existente (`section` com `form` + `resultBox`) no Shell Reativo `.split-grid`,
 * montando a barra de relatório `report-core.js`, hidratando sessão em memória + `#s=`,
 * vinculando campos condicionais e ativando recálculo automático (sem resultados ocultos).
 *
 * @param {{
 *   doc?: Document,
 *   slug: string,
 *   title: string,
 *   resultTitle?: string,
 *   badgeText?: string,
 *   badgeClass?: string,
 *   form: HTMLFormElement,
 *   resultBox: HTMLElement,
 *   mode?: "instant" | "debounced" | "hybrid",
 *   debounceMs?: number,
 *   runImmediately?: boolean,
 *   sessionStore?: { getAll: () => Record<string, unknown>, setMany: (patch: Record<string, unknown>) => unknown } | null,
 *   sessionBindings?: Record<string, string>,
 *   pendingShareState?: { format: string, slug: string, params?: Record<string, string>, fields?: Record<string, string> } | null,
 *   clearPendingShareState?: () => void,
 *   baseShareUrl: string,
 *   getCustomShareUrl?: () => string | null,
 *   competencia?: string,
 *   category?: string,
 *   subtitle?: string,
 *   enableShareCard?: boolean,
 *   legalNotice?: string,
 *   onTriggerCompute: () => void,
 *   onAfterHydrate?: () => void,
 * }} opts
 */
export function enhancePanelWithReactiveShell(opts) {
  const doc = opts.doc || opts.form.ownerDocument;
  const form = opts.form;
  const resultBox = opts.resultBox;

  // 1) Pré-preenchimento a partir da sessão anônima em memória (sem sobrescrever se vazio)
  if (opts.sessionStore && opts.sessionBindings) {
    const snap = opts.sessionStore.getAll();
    /** @type {Record<string, string>} */
    const fromSession = {};
    for (const [sessionKey, formFieldName] of Object.entries(opts.sessionBindings)) {
      const val = snap[sessionKey];
      if (val !== undefined && val !== null && String(val).trim() !== "") {
        fromSession[formFieldName] = String(val);
      }
    }
    applyFieldsToForm(form, fromSession);
  }

  // 2) Hidratação de link compartilhado #s= (Raio-X legado ou ecobr-v1)
  if (opts.pendingShareState && (!opts.pendingShareState.slug || opts.pendingShareState.slug === opts.slug)) {
    if (opts.pendingShareState.format === "raio-x-legacy") {
      applyFieldsToForm(form, mapLegacyRaioXParamsToFormFields(opts.pendingShareState.params, opts.slug));
    } else if (opts.pendingShareState.format === "ecobr-v1" && opts.pendingShareState.fields) {
      applyFieldsToForm(form, opts.pendingShareState.fields);
    }
    if (typeof opts.clearPendingShareState === "function") {
      opts.clearPendingShareState();
    }
  }

  if (typeof opts.onAfterHydrate === "function") {
    opts.onAfterHydrate();
  }

  // 3) Divulgação progressiva (data-show-when / data-show-when-checked)
  const syncConditional = bindConditionalFields(form);

  // 4) Montagem do .split-grid padronizado com .result-sheet sempre visível
  const { section, formCol, resultCol, toolbarHost } = mountSplitGrid(doc, {
    slug: opts.slug,
    resultTitle: opts.resultTitle || `Resultado — ${opts.title}`,
    formEl: form,
    resultEl: resultBox,
    badgeText: opts.badgeText,
    badgeClass: opts.badgeClass,
  });

  // 5) Barra de relatório ecobr-kit (Imprimir/PDF, Copiar resumo, Copiar link #s=, QR Code, Cartão PNG)
  mountCampoReportToolbar(toolbarHost, {
    doc,
    title: opts.title,
    slug: opts.slug,
    category: opts.category,
    subtitle: opts.subtitle,
    competencia: opts.competencia || "Base 2026-12 / 2027-01",
    enableShareCard: opts.enableShareCard,
    formEl: form,
    resultEl: resultBox,
    legalNotice: opts.legalNotice,
    getShareUrl: () => {
      if (typeof opts.getCustomShareUrl === "function") {
        const custom = opts.getCustomShareUrl();
        if (custom) return custom;
      }
      const built = encodeToolShareUrl(opts.baseShareUrl, opts.slug, collectFormShareFields(form));
      return built && !built.tooLong && built.url ? built.url : null;
    },
  });

  // 6) Sincronização de saída para sessão anônima em memória
  const syncOutToSession = () => {
    if (!opts.sessionStore || !opts.sessionBindings) return;
    /** @type {Record<string, string>} */
    const patch = {};
    for (const [sessionKey, formFieldName] of Object.entries(opts.sessionBindings)) {
      if (!SAFE_FIELD_NAME_RE.test(formFieldName)) continue;
      const ctrl = form.querySelector(`[name="${formFieldName}"]`);
      if (!ctrl || ctrl.disabled) continue;
      const val = String(ctrl.value ?? "").trim();
      if (val) patch[sessionKey] = val;
    }
    if (Object.keys(patch).length > 0) {
      opts.sessionStore.setMany(patch);
    }
  };

  // 7) Controlador reativo (init imediato + debounce 300ms / modo híbrido)
  const jumpBtn = doc.getElementById("btn-jump-result");
  const controller = createReactiveController({
    form,
    mode: opts.mode || "hybrid",
    debounceMs: opts.debounceMs ?? 300,
    runImmediately: opts.runImmediately !== false,
    onCompute: (source) => {
      syncConditional();
      if (source !== "init") syncOutToSession();
      opts.onTriggerCompute();
    },
    onUpdated: () => {
      pulseJumpResultButton(jumpBtn);
    },
  });

  return { section, formCol, resultCol, toolbarHost, controller, syncConditional };
}
