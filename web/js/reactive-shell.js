/**
 * Motor do Shell Reativo Padronizado (.split-grid, .result-sheet, debounce 300ms,
 * divulgação progressiva data-show-when e botão mobile "Ver resultado ↓").
 */

/**
 * Cria um controlador reativo para qualquer formulário de calculadora.
 * - `instant` / `debounced`: recalcula automaticamente ao digitar/alterar e na carga inicial.
 * - `hybrid`: selects/checkboxes/radios recalculam imediatamente; campos texto usam debounce (300ms).
 * @param {{
 *   form: HTMLFormElement,
 *   mode?: "instant" | "debounced" | "hybrid",
 *   debounceMs?: number,
 *   runImmediately?: boolean,
 *   onCompute: (source: "init" | "input" | "change" | "submit") => void,
 *   onUpdated?: () => void,
 * }} options
 */
export function createReactiveController({
  form,
  mode = "hybrid",
  debounceMs = 300,
  runImmediately = true,
  onCompute,
  onUpdated,
}) {
  /** @type {ReturnType<typeof setTimeout> | null} */
  let timer = null;
  let runCount = 0;

  const execute = (source) => {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
    runCount += 1;
    onCompute(source);
    if (typeof onUpdated === "function") onUpdated();
  };

  const schedule = (source) => {
    if (mode === "instant" || debounceMs <= 0) {
      execute(source);
      return;
    }
    if (timer !== null) clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      execute(source);
    }, debounceMs);
  };

  const handleInput = (ev) => {
    const target = ev?.target;
    if (target?.dataset?.reactiveIgnore === "1") return;
    const type = String(target?.type || "").toLowerCase();
    const tag = String(target?.tagName || "").toUpperCase();
    if (tag === "SELECT" || type === "checkbox" || type === "radio") {
      return;
    }
    schedule("input");
  };

  const handleChange = (ev) => {
    const target = ev?.target;
    if (target?.dataset?.reactiveIgnore === "1") return;
    execute("change");
  };

  const handleSubmit = (ev) => {
    if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
    execute("submit");
  };

  form.addEventListener("input", handleInput);
  form.addEventListener("change", handleChange);
  form.addEventListener("submit", handleSubmit);

  if (runImmediately) {
    execute("init");
  }

  return {
    trigger: () => execute("change"),
    getRunCount: () => runCount,
    destroy() {
      if (timer !== null) clearTimeout(timer);
      form.removeEventListener("input", handleInput);
      form.removeEventListener("change", handleChange);
      form.removeEventListener("submit", handleSubmit);
    },
  };
}

/**
 * Avalia e aplica visibilidade condicional em campos com `data-show-when="campo=v1,v2"`
 * ou `data-show-when-checked="campo"` (divulgação progressiva acessível).
 * @param {HTMLFormElement} form
 */
export function syncConditionalFields(form) {
  const nodes = form.querySelectorAll("[data-show-when], [data-show-when-checked]");
  for (const node of nodes) {
    let visible = true;
    const whenRule = node.getAttribute("data-show-when");
    if (whenRule) {
      const [fieldName, allowedRaw] = whenRule.split("=");
      const allowed = String(allowedRaw || "")
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const ctrl = form.querySelector(`[name="${fieldName}"]`);
      const current = ctrl ? String(ctrl.value ?? "") : "";
      visible = allowed.includes(current);
    }
    const checkedField = node.getAttribute("data-show-when-checked");
    if (visible && checkedField) {
      const chk = form.querySelector(`[name="${checkedField}"]`);
      visible = Boolean(chk && "checked" in chk && chk.checked);
    }
    node.hidden = !visible;
    node.setAttribute("aria-hidden", visible ? "false" : "true");
    const controls = node.querySelectorAll("input, select, textarea");
    for (const c of controls) {
      if (c.getAttribute("data-always-enabled") === "true") continue;
      c.disabled = !visible;
    }
  }
}

/**
 * Vincula `syncConditionalFields` automaticamente a alterações do formulário.
 * @param {HTMLFormElement} form
 */
export function bindConditionalFields(form) {
  const sync = () => syncConditionalFields(form);
  form.addEventListener("change", sync);
  form.addEventListener("input", sync);
  sync();
  return sync;
}

/**
 * Monta o container padronizado `.split-grid` (formulário à esquerda + `.result-sheet` sempre visível à direita).
 * @param {Document} doc
 * @param {{
 *   slug: string,
 *   resultTitle?: string,
 *   formEl: HTMLElement,
 *   resultEl: HTMLElement,
 *   badgeText?: string,
 *   badgeClass?: string,
 * }} options
 */
export function mountSplitGrid(doc, options) {
  const section = doc.createElement("section");
  section.id = `panel-${options.slug}`;
  section.className = "split-grid";

  const formCol = doc.createElement("div");
  formCol.className = "split-form-col";
  formCol.appendChild(options.formEl);

  const resultCol = doc.createElement("aside");
  resultCol.className = "split-result-col result-sheet";
  resultCol.id = `sheet-${options.slug}`;
  resultCol.setAttribute("aria-label", options.resultTitle || "Resultado em tempo real");

  const sheetHeader = doc.createElement("div");
  sheetHeader.className = "sheet-header";

  const titleWrap = doc.createElement("div");
  const titleEl = doc.createElement("h2");
  titleEl.className = "sheet-title";
  titleEl.textContent = options.resultTitle || "Resultado em tempo real";
  titleWrap.appendChild(titleEl);
  sheetHeader.appendChild(titleWrap);

  if (options.badgeText) {
    const badge = doc.createElement("span");
    badge.className = options.badgeClass || "badge";
    badge.textContent = options.badgeText;
    sheetHeader.appendChild(badge);
  }

  const toolbarHost = doc.createElement("div");
  toolbarHost.className = "report-toolbar-host";
  toolbarHost.setAttribute("data-report-toolbar", "true");

  resultCol.appendChild(sheetHeader);
  resultCol.appendChild(toolbarHost);
  resultCol.appendChild(options.resultEl);

  section.appendChild(formCol);
  section.appendChild(resultCol);

  return { section, formCol, resultCol, toolbarHost };
}

/**
 * Atualiza o indicador visual no botão mobile "Ver resultado ↓".
 * @param {HTMLElement | null} jumpBtn
 */
export function pulseJumpResultButton(jumpBtn) {
  if (!jumpBtn) return;
  jumpBtn.classList.add("has-fresh-result");
  if (typeof setTimeout === "function") {
    setTimeout(() => jumpBtn.classList.remove("has-fresh-result"), 1200);
  }
}

/**
 * Registra atalhos globais de teclado acessíveis:
 * - `/` fora de campos editáveis e sem `<dialog open>`: foca busca no hub ou abre paleta nas ferramentas.
 * - `Escape` sem `<dialog open>`: fecha popovers abertos (QR Code e autocomplete de municípios).
 * @param {{
 *   doc?: Document | null,
 *   win?: Window | null,
 *   getActiveTab?: () => string,
 *   focusHubSearch?: () => void,
 *   openCommandPalette?: () => void,
 *   closePopovers?: () => boolean | void,
 * }} [options]
 * @returns {() => void} Função de limpeza que remove os listeners registrados.
 */
export function bindCampoKeyboardShortcuts({
  doc = null,
  win = null,
  getActiveTab = () => "hub",
  focusHubSearch = () => {},
  openCommandPalette = () => {},
  closePopovers = () => {},
} = {}) {
  const eventTarget =
    doc && typeof doc.addEventListener === "function"
      ? doc
      : win && typeof win.addEventListener === "function"
        ? win
        : null;
  if (!eventTarget) return () => {};

  const queryDoc = doc || (win && win.document ? win.document : null);

  /** @param {KeyboardEvent} ev */
  const onKeydown = (ev) => {
    if (!ev || ev.defaultPrevented) return;
    const hasOpenDialog = Boolean(queryDoc?.querySelector?.("dialog[open]"));
    if (hasOpenDialog) return;

    if (ev.key === "Escape") {
      const closed = closePopovers();
      if (closed) ev.preventDefault?.();
      return;
    }

    if (ev.key !== "/" || ev.ctrlKey || ev.metaKey || ev.altKey) return;

    const target = /** @type {HTMLElement | null} */ (ev.target);
    const tag = String(target?.tagName || "").toUpperCase();
    const rawCE =
      typeof target?.getAttribute === "function" ? target.getAttribute("contenteditable") : null;
    const isEditableAttr =
      rawCE !== null && !["false", "inherit"].includes(rawCE.toLowerCase());
    const insideEditable =
      typeof target?.closest === "function" &&
      Boolean(
        target.closest(
          '[contenteditable=""], [contenteditable="true" i], [contenteditable="plaintext-only" i]',
        ),
      );
    if (
      tag === "INPUT" ||
      tag === "TEXTAREA" ||
      tag === "SELECT" ||
      Boolean(target?.isContentEditable) ||
      isEditableAttr ||
      insideEditable
    ) {
      return;
    }

    ev.preventDefault?.();
    if (getActiveTab() === "hub") {
      focusHubSearch();
    } else {
      openCommandPalette();
    }
  };

  eventTarget.addEventListener("keydown", onKeydown);
  return () => {
    eventTarget.removeEventListener?.("keydown", onKeydown);
  };
}

/**
 * Fecha popovers abertos (QR Code e autocomplete de municípios), mantendo `aria-expanded`
 * sincronizado e devolvendo o foco ao controle de abertura quando aplicável.
 * @param {Document | null | undefined} doc
 * @returns {boolean} `true` se algum popover foi fechado.
 */
export function closeCampoPopovers(doc) {
  if (!doc || typeof doc.querySelectorAll !== "function") return false;
  let closedAny = false;
  let focusRestored = false;
  for (const pop of doc.querySelectorAll(".share-qr-popover:not(.is-hidden)")) {
    const hadFocusInside = Boolean(doc.activeElement && pop.contains?.(doc.activeElement));
    pop.classList.add("is-hidden");
    closedAny = true;
    if (pop.id && typeof doc.querySelector === "function") {
      const opener = doc.querySelector(`[aria-controls="${pop.id}"]`);
      if (opener) {
        opener.setAttribute("aria-expanded", "false");
        if (!focusRestored && (hadFocusInside || doc.activeElement === opener)) {
          opener.focus?.();
          focusRestored = true;
        }
      }
    }
  }
  for (const list of doc.querySelectorAll(".muni-suggestions:not(.is-hidden)")) {
    const hadFocusInside = Boolean(doc.activeElement && list.contains?.(doc.activeElement));
    list.classList.add("is-hidden");
    closedAny = true;
    const picker = list.closest?.(".muni-picker");
    const input = picker?.querySelector?.('input[type="text"]');
    if (input) {
      input.setAttribute("aria-expanded", "false");
      if (!focusRestored && hadFocusInside) {
        input.dataset.suppressFocusOpen = "1";
        input.focus?.();
        focusRestored = true;
      }
    }
  }
  return closedAny;
}
