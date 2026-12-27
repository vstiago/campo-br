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
      execute("change");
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
