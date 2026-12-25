/**
 * Componentes de navegação global do Ecossistema Aberto BR:
 * Micro-Bar entre portais e Paleta de Comandos acessível (Ctrl+K / Cmd+K).
 */

export function normalizeSearchText(raw) {
  return String(raw ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[º°]/g, "o")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

export function formatShortcutLabel(win = null) {
  const w = win || (typeof window !== "undefined" ? window : null);
  const nav = w?.navigator || (typeof navigator !== "undefined" ? navigator : null);
  const platform = String(nav?.userAgentData?.platform || nav?.platform || nav?.userAgent || "");
  return /mac|iphone|ipad|ipod/i.test(platform) ? "⌘K" : "Ctrl+K";
}

export function bindHubSearchShortcuts(
  inputEl,
  { clearBtn = null, onClear = null, doc = null } = {},
) {
  if (!inputEl) return { syncClear() {}, destroy() {} };
  const d = doc || inputEl.ownerDocument || (typeof document !== "undefined" ? document : null);

  const syncClear = () => {
    if (clearBtn) {
      clearBtn.hidden = String(inputEl.value || "").trim().length === 0;
    }
  };

  const handleClear = () => {
    inputEl.value = "";
    syncClear();
    if (typeof onClear === "function") {
      onClear();
    } else if (typeof inputEl.dispatchEvent === "function" && typeof Event === "function") {
      inputEl.dispatchEvent(new Event("input", { bubbles: true }));
    }
    inputEl.focus?.();
  };

  const onInput = () => {
    syncClear();
  };

  const onInputKeydown = (ev) => {
    if (ev.key === "Escape" && String(inputEl.value || "").length > 0) {
      ev.preventDefault?.();
      handleClear();
    }
  };

  const onDocKeydown = (ev) => {
    if (ev.key !== "/" || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const target = ev.target;
    const tag = String(target?.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target?.isContentEditable) {
      return;
    }
    if (typeof inputEl.offsetParent !== "undefined" && inputEl.offsetParent === null) {
      return;
    }
    ev.preventDefault?.();
    inputEl.focus?.();
  };

  inputEl.addEventListener?.("input", onInput);
  inputEl.addEventListener?.("keydown", onInputKeydown);
  clearBtn?.addEventListener?.("click", handleClear);
  d?.addEventListener?.("keydown", onDocKeydown);
  syncClear();

  return {
    syncClear,
    destroy() {
      inputEl.removeEventListener?.("input", onInput);
      inputEl.removeEventListener?.("keydown", onInputKeydown);
      clearBtn?.removeEventListener?.("click", handleClear);
      d?.removeEventListener?.("keydown", onDocKeydown);
    },
  };
}

export function renderEcoMicroBar(
  hostEl,
  {
    currentSiteId = "",
    currentSiteHref = "",
    registry = null,
    includeDevLink = false,
    devUrl = "https://vstiago.github.io/dev/",
    utilsEl = null,
    doc = null,
  } = {},
) {
  if (!hostEl) return null;
  const d = doc || hostEl.ownerDocument || (typeof document !== "undefined" ? document : null);
  if (!d) return null;

  const sites = Array.isArray(registry?.sites) ? registry.sites : [];
  hostEl.innerHTML = "";

  const inner = d.createElement("div");
  inner.className = "eco-microbar-inner";

  const nav = d.createElement("nav");
  nav.className = "eco-microbar-nav";
  nav.setAttribute("aria-label", "Portais do Ecossistema Aberto BR");

  for (const site of sites) {
    if (!site?.url || !site?.navLabel) continue;
    const isCurrent = site.id === currentSiteId;
    const link = d.createElement("a");
    link.className = "eco-pill";
    link.href = isCurrent && currentSiteHref ? currentSiteHref : site.url;
    link.textContent = site.navLabel;
    if (isCurrent) {
      link.setAttribute("aria-current", "page");
    }
    nav.appendChild(link);
  }

  if (includeDevLink && devUrl) {
    const isDevCurrent = currentSiteId === "dev";
    const devLink = d.createElement("a");
    devLink.className = "eco-pill";
    devLink.href = isDevCurrent && currentSiteHref ? currentSiteHref : devUrl;
    devLink.textContent = "Dev & MCP";
    if (isDevCurrent) {
      devLink.setAttribute("aria-current", "page");
    }
    nav.appendChild(devLink);
  }

  inner.appendChild(nav);

  if (utilsEl) {
    utilsEl.classList?.add?.("eco-microbar-utils");
    inner.appendChild(utilsEl);
  }

  hostEl.appendChild(inner);
  return inner;
}

export function createCommandPalette({
  items = [],
  onSelect = null,
  placeholder = "Buscar ferramenta ou assunto...",
  emptyMessage = "Nenhum item encontrado para essa busca.",
  triggerEl = null,
  shortcut = true,
  doc = null,
  win = null,
} = {}) {
  const w = win || (typeof window !== "undefined" ? window : null);
  const d = doc || w?.document || (typeof document !== "undefined" ? document : null);
  if (!d) {
    throw new Error("Documento indisponível para criar a Paleta de Comandos.");
  }

  let allItems = Array.isArray(items) ? [...items] : [];
  let filtered = [...allItems];
  let activeIndex = 0;
  let lastTriggerEl = null;
  const listId = `eco-cmd-list-${Math.random().toString(36).slice(2, 8)}`;

  const dialog = d.createElement("dialog");
  dialog.className = "eco-cmd-dialog no-print";
  dialog.setAttribute("aria-label", "Busca rápida no portal");

  const header = d.createElement("div");
  header.className = "eco-cmd-header";

  const input = d.createElement("input");
  input.type = "search";
  input.className = "eco-cmd-search";
  input.placeholder = placeholder;
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", listId);
  input.setAttribute("aria-expanded", "false");
  input.setAttribute("aria-label", placeholder);
  input.setAttribute("autocomplete", "off");

  const escHint = d.createElement("span");
  escHint.className = "eco-cmd-kbd";
  escHint.textContent = "ESC";

  header.appendChild(input);
  header.appendChild(escHint);

  const list = d.createElement("ul");
  list.id = listId;
  list.className = "eco-cmd-list";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Resultados da busca");

  dialog.appendChild(header);
  dialog.appendChild(list);
  d.body?.appendChild?.(dialog);

  const scoreItem = (item, normalizedQuery, tokens) => {
    if (!normalizedQuery) return 1;
    const titleNorm = normalizeSearchText(item?.title || "");
    const metaNorm = normalizeSearchText(`${item?.category || ""} ${item?.site || ""}`);
    const kwNorm = normalizeSearchText(
      Array.isArray(item?.keywords) ? item.keywords.join(" ") : item?.keywords || "",
    );
    const haystack = `${titleNorm} ${kwNorm} ${metaNorm}`;
    for (const tok of tokens) {
      if (!haystack.includes(tok)) return 0;
    }
    let score = 10;
    if (titleNorm === normalizedQuery) score += 100;
    else if (titleNorm.startsWith(normalizedQuery)) score += 60;
    else if (titleNorm.includes(normalizedQuery)) score += 35;
    if (kwNorm.includes(normalizedQuery)) score += 20;
    return score;
  };

  const renderList = ({ scrollToActive = false } = {}) => {
    list.innerHTML = "";
    if (filtered.length === 0) {
      input.removeAttribute?.("aria-activedescendant");
      const emptyLi = d.createElement("li");
      emptyLi.className = "eco-cmd-empty";
      emptyLi.setAttribute("role", "presentation");
      emptyLi.textContent = emptyMessage;
      list.appendChild(emptyLi);
      return;
    }

    if (activeIndex < 0 || activeIndex >= filtered.length) {
      activeIndex = 0;
    }

    let activeEl = null;
    filtered.forEach((item, index) => {
      const optId = `${listId}-opt-${index}`;
      const isSelected = index === activeIndex;
      const li = d.createElement("li");
      li.id = optId;
      li.className = isSelected ? "eco-cmd-item is-active" : "eco-cmd-item";
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", String(isSelected));

      const titleSpan = d.createElement("span");
      titleSpan.className = "eco-cmd-title";
      titleSpan.textContent = item.title || item.id || "";
      li.appendChild(titleSpan);

      const metaText = [item.category, item.site].filter(Boolean).join(" · ");
      if (metaText) {
        const metaSpan = d.createElement("span");
        metaSpan.className = "eco-cmd-meta";
        metaSpan.textContent = metaText;
        li.appendChild(metaSpan);
      }

      li.addEventListener("click", () => {
        chooseItem(item);
      });

      if (isSelected) {
        activeEl = li;
        input.setAttribute("aria-activedescendant", optId);
      }
      list.appendChild(li);
    });

    if (scrollToActive && activeEl && typeof activeEl.scrollIntoView === "function") {
      activeEl.scrollIntoView({ block: "nearest" });
    }
  };

  const applyQuery = (rawQuery) => {
    const norm = normalizeSearchText(rawQuery);
    const tokens = norm ? norm.split(/\s+/).filter(Boolean) : [];
    if (tokens.length === 0) {
      filtered = [...allItems];
    } else {
      filtered = allItems
        .map((item) => ({ item, score: scoreItem(item, norm, tokens) }))
        .filter((entry) => entry.score > 0)
        .sort((a, b) => b.score - a.score)
        .map((entry) => entry.item);
    }
    activeIndex = 0;
    renderList();
  };

  const close = ({ restoreFocus = true } = {}) => {
    if (typeof dialog.close === "function" && dialog.open) {
      dialog.close();
    } else {
      dialog.open = false;
      dialog.removeAttribute?.("open");
    }
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute?.("aria-activedescendant");
    if (restoreFocus && lastTriggerEl && typeof lastTriggerEl.focus === "function") {
      lastTriggerEl.focus();
    }
  };

  const chooseItem = (item) => {
    close({ restoreFocus: false });
    if (typeof onSelect === "function") {
      onSelect(item);
    } else if (item?.url && w?.location) {
      w.location.href = item.url;
    }
  };

  const open = () => {
    lastTriggerEl = d.activeElement || triggerEl || null;
    input.value = "";
    applyQuery("");
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.open = true;
      dialog.setAttribute?.("open", "");
    }
    input.setAttribute("aria-expanded", "true");
    input.focus?.();
  };

  const onInput = () => {
    applyQuery(input.value);
  };

  const onInputKeydown = (ev) => {
    if (ev.key === "ArrowDown") {
      ev.preventDefault?.();
      if (filtered.length > 0) {
        activeIndex = (activeIndex + 1) % filtered.length;
        renderList({ scrollToActive: true });
      }
    } else if (ev.key === "ArrowUp") {
      ev.preventDefault?.();
      if (filtered.length > 0) {
        activeIndex = (activeIndex - 1 + filtered.length) % filtered.length;
        renderList({ scrollToActive: true });
      }
    } else if (ev.key === "Enter") {
      if (filtered[activeIndex]) {
        ev.preventDefault?.();
        chooseItem(filtered[activeIndex]);
      }
    } else if (ev.key === "Escape") {
      ev.preventDefault?.();
      close({ restoreFocus: true });
    }
  };

  const onDialogClick = (ev) => {
    if (ev.target === dialog) {
      close({ restoreFocus: true });
    }
  };

  const onDialogCancel = (ev) => {
    ev.preventDefault?.();
    close({ restoreFocus: true });
  };

  const onTriggerClick = () => {
    open();
  };

  const onGlobalKeydown = (ev) => {
    if (!shortcut) return;
    if ((ev.ctrlKey || ev.metaKey) && String(ev.key || "").toLowerCase() === "k") {
      if (dialog.open) {
        ev.preventDefault?.();
        close({ restoreFocus: true });
        return;
      }
      const target = ev.target;
      const tag = String(target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target?.isContentEditable) {
        return;
      }
      ev.preventDefault?.();
      open();
    }
  };

  input.addEventListener("input", onInput);
  input.addEventListener("keydown", onInputKeydown);
  dialog.addEventListener("click", onDialogClick);
  dialog.addEventListener("cancel", onDialogCancel);
  triggerEl?.addEventListener("click", onTriggerClick);
  d.addEventListener?.("keydown", onGlobalKeydown);

  return {
    open,
    close,
    getFiltered: () => [...filtered],
    getActiveIndex: () => activeIndex,
    setItems(nextItems) {
      allItems = Array.isArray(nextItems) ? [...nextItems] : [];
      applyQuery(input.value);
    },
    destroy() {
      input.removeEventListener?.("input", onInput);
      input.removeEventListener?.("keydown", onInputKeydown);
      dialog.removeEventListener?.("click", onDialogClick);
      dialog.removeEventListener?.("cancel", onDialogCancel);
      triggerEl?.removeEventListener?.("click", onTriggerClick);
      d.removeEventListener?.("keydown", onGlobalKeydown);
      dialog.remove?.();
    },
  };
}
