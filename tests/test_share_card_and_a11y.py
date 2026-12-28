"""Testes Node v22 para exportação PNG (share-card.js), atalhos de teclado e A11y/contraste."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _require_node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não disponível no ambiente")
    return node


def test_share_card_export_and_rural_pii_guard_node() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import {
  SHARE_CARD_SLUGS,
  encodeToolShareUrl,
  exportCampoShareCard,
} from "./web/js/session-share.js";

function createMockCanvas({
  ctxAvailable = true,
  dataUrl = "data:image/png;base64,iVBORw0KGgo=",
} = {}) {
  const fillRectCalls = [];
  const fillTextCalls = [];
  const ctx = ctxAvailable
    ? {
        font: "",
        fillStyle: "",
        strokeStyle: "",
        lineWidth: 1,
        textBaseline: "alphabetic",
        measureText(text) {
          return { width: String(text ?? "").length * 8 };
        },
        beginPath() {},
        roundRect() {},
        moveTo() {},
        lineTo() {},
        quadraticCurveTo() {},
        closePath() {},
        fill() {},
        stroke() {},
        fillRect(x, y, w, h) {
          fillRectCalls.push([x, y, w, h]);
        },
        fillText(text, x, y) {
          fillTextCalls.push(String(text));
        },
      }
    : null;
  return {
    width: 0,
    height: 0,
    fillRectCalls,
    fillTextCalls,
    getContext(kind) {
      return kind === "2d" ? ctx : null;
    },
    toDataURL() {
      return dataUrl;
    },
  };
}

function createMockDoc(canvasOpts = {}) {
  const canvases = [];
  const downloads = [];
  return {
    canvases,
    downloads,
    body: {
      appendChild() {},
    },
    createElement(tag) {
      if (tag === "canvas") {
        const c = createMockCanvas(canvasOpts);
        canvases.push(c);
        return c;
      }
      if (tag === "a") {
        const link = {
          href: "",
          download: "",
          clicked: false,
          removed: false,
          click() {
            this.clicked = true;
            downloads.push({ href: this.href, download: this.download });
          },
          remove() {
            this.removed = true;
          },
        };
        return link;
      }
      return {
        textContent: "",
        setAttribute() {},
        appendChild() {},
        remove() {},
      };
    },
  };
}

function makeResultEl(kpis, extraLines = [], headerText = "Cabeçalho que deve ser ignorado") {
  const makeNode = (tag, text, attrs = {}, cls = [], children = []) => ({
    tagName: tag,
    textContent: text,
    classList: { contains: (name) => cls.includes(name) },
    getAttribute: (k) => attrs[k] ?? null,
    closest(sel) {
      if (sel === ".sheet-header" && attrs._inHeader) return {};
      return null;
    },
    querySelector(sel) {
      for (const ch of children) {
        if (
          (sel.includes(".kpi-label") && ch.classList.contains("kpi-label")) ||
          (sel.includes(".kpi-value") && ch.classList.contains("kpi-value"))
        ) {
          return ch;
        }
      }
      return null;
    },
  });

  const nodes = [];
  if (headerText) {
    nodes.push(makeNode("H3", headerText, { _inHeader: true }));
  }
  for (const [label, value] of kpis) {
    nodes.push(
      makeNode(
        "DIV",
        `${label} ${value}`,
        { "data-share-highlight": "true" },
        ["kpi-card", "kpi-box"],
        [
          makeNode("DIV", label, { "data-share-label": "true" }, ["kpi-label"]),
          makeNode("DIV", value, { "data-share-value": "true" }, ["kpi-value"]),
        ],
      ),
    );
  }
  for (const extra of extraLines) {
    nodes.push(makeNode("P", extra));
  }
  return {
    textContent: "",
    querySelectorAll() {
      return nodes;
    },
  };
}

const targetSlugs = ["raio-x", "romaneio-graos", "funrural", "pf-vs-pj-rural"];
assert.equal(SHARE_CARD_SLUGS.size, 4);
for (const slug of targetSlugs) {
  assert.ok(SHARE_CARD_SLUGS.has(slug), `Slug obrigatório ausente: ${slug}`);
  const doc = createMockDoc();
  const share = encodeToolShareUrl(`https://vstiago.github.io/campo-br/${slug}/`, slug, {
    area_total_ha: "120",
    receita_bruta_anual_brl: "800000",
  });
  assert.ok(share && share.url.includes("&s="), `URL opaca inválida para ${slug}`);

  const resultEl = makeResultEl(
    [
      ["Indicador principal", "R$ 125.000,00"],
      ["Economia estimada", "R$ 18.400,00/ano"],
    ],
    [
      "Privacidade: Sem cadastro e sem envio de dados.",
      "CPF vazado: 123.456.789-01",
      "CAR vazado: MT-5107925-0123456789ABCDEF0123456789ABCDEF",
      "CCIR vazado: 123.456.789.012-3",
      "NIRF vazado: 1.234.567-8",
      "CAF vazado: CAF 2026-123456789",
      "Matrícula vazada: matrícula nº 45678",
      "Coord vazada: -12.5425, -55.7211",
    ],
  );

  const res = exportCampoShareCard({
    slug,
    title: `Simulador ${slug}`,
    subtitle: "Resumo informativo offline",
    category: "Diagnóstico & Tributos",
    competencia: "Base 2027-01",
    resultEl,
    shareUrl: share.url,
    legalNotice: "Resultado informativo offline.",
    doc,
  });

  assert.equal(res.ok, true, `Falha inesperada em ${slug}: ${res.error ?? ""}`);
  assert.equal(res.filename, `campo-br-${slug}-resumo.png`);
  assert.ok(res.dataUrl.startsWith("data:image/png;base64,"));
  assert.equal(doc.downloads.length, 1);
  assert.equal(doc.downloads[0].download, `campo-br-${slug}-resumo.png`);

  const canvas = doc.canvases[0];
  assert.ok(canvas.fillRectCalls.length > 5, "QR Code não desenhou módulos via fillRect");
  const drawnText = canvas.fillTextCalls.join(" | ");
  assert.ok(
    drawnText.includes("Indicador principal:"),
    `Highlight ausente em ${slug}: ${drawnText}`,
  );
  assert.ok(drawnText.includes("Economia estimada:"), `Segundo highlight ausente em ${slug}`);
  assert.ok(!drawnText.includes("Cabeçalho que deve ser ignorado"));
  assert.ok(!drawnText.includes("Privacidade: Sem cadastro"));
  assert.ok(!drawnText.includes("123.456.789-01"));
  assert.ok(!drawnText.includes("0123456789ABCDEF"));
  assert.ok(!drawnText.includes("123.456.789.012-3"));
  assert.ok(!drawnText.includes("1.234.567-8"));
  assert.ok(!drawnText.includes("2026-123456789"));
  assert.ok(!drawnText.includes("45678"));
  assert.ok(!drawnText.includes("-12.5425"));
}

// Bloqueio explícito em metadados e URL (PII genérica + rural)
const blockedCases = [
  ["CPF no título", { title: "Produtor 123.456.789-01" }],
  ["email no subtítulo", { subtitle: "contato@fazenda.com.br" }],
  ["CAR na categoria", { category: "MT-5107925-0123456789ABCDEF0123456789ABCDEF" }],
  ["CCIR na competência", { competencia: "CCIR 123.456.789.012-3" }],
  ["NIRF no aviso", { legalNotice: "NIRF 1.234.567-8" }],
  ["CAF no subtítulo", { subtitle: "SDW1234567890" }],
  ["matrícula no título", { title: "Matrícula nº 99887" }],
  ["coords privadas no subtítulo", { subtitle: "Local -15.7942, -47.8822" }],
  ["CPF na URL", { shareUrl: "https://vstiago.github.io/campo-br/funrural/#s=12345678901" }],
  [
    "CAR cru no token s=",
    {
      shareUrl:
        "https://vstiago.github.io/campo-br/funrural/#funrural&s=" +
        "MT-5107925-0123456789ABCDEF0123456789ABCDEF",
    },
  ],
  [
    "coords na URL",
    {
      shareUrl: "https://vstiago.github.io/campo-br/raio-x/?lat=-12.5425&lon=-55.7211",
    },
  ],
];
for (const [label, override] of blockedCases) {
  const doc = createMockDoc();
  const out = exportCampoShareCard({
    slug: "funrural",
    title: "FUNRURAL 2027",
    subtitle: "Comparativo",
    category: "Tributação",
    competencia: "Base 2027-01",
    resultEl: makeResultEl([["Opção", "Folha"]]),
    shareUrl: "https://vstiago.github.io/campo-br/funrural/",
    legalNotice: "Informativo.",
    doc,
    ...override,
  });
  assert.equal(out.ok, false, `Deveria bloquear caso: ${label}`);
  assert.ok(out.error.includes("privacidade"), `Mensagem inesperada para ${label}: ${out.error}`);
  assert.equal(doc.downloads.length, 0);
}

// Tratamento limpo quando Canvas 2D está indisponível ou toDataURL falha
const noCtxDoc = createMockDoc({ ctxAvailable: false });
const noCtxRes = exportCampoShareCard({
  slug: "funrural",
  title: "FUNRURAL 2027",
  resultEl: makeResultEl([["Opção", "Folha"]]),
  doc: noCtxDoc,
});
assert.equal(noCtxRes.ok, false);
assert.ok(noCtxRes.error.includes("2D"));

const emptyUrlDoc = createMockDoc({ ctxAvailable: true, dataUrl: "" });
const emptyUrlRes = exportCampoShareCard({
  slug: "funrural",
  title: "FUNRURAL 2027",
  resultEl: makeResultEl([["Opção", "Folha"]]),
  doc: emptyUrlDoc,
});
assert.equal(emptyUrlRes.ok, false);
assert.ok(emptyUrlRes.error.includes("PNG"));

console.log("OK_SHARE_CARD");
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True
    )
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "OK_SHARE_CARD" in proc.stdout


def test_report_toolbar_and_keyboard_shortcuts_node() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import { mountCampoReportToolbar } from "./web/js/session-share.js";
import { bindCampoKeyboardShortcuts } from "./web/js/reactive-shell.js";

function makeClassList(initial = []) {
  const set = new Set(initial);
  return {
    add: (...names) => names.forEach((n) => set.add(n)),
    remove: (...names) => names.forEach((n) => set.delete(n)),
    contains: (n) => set.has(n),
    toggle: (n, force) => {
      if (force === undefined) {
        return set.has(n) ? set.delete(n) : set.add(n);
      }
      return force ? set.add(n) : set.delete(n);
    },
  };
}

function createFakeDom({ hasOpenDialog = false } = {}) {
  const docListeners = new Map();
  let focusedEl = null;
  let dialogOpen = hasOpenDialog;

  const makeEl = (tag) => {
    const listeners = new Map();
    const attrs = new Map();
    const children = [];
    let rawClassName = "";
    const el = {
      tagName: tag.toUpperCase(),
      id: "",
      type: "",
      textContent: "",
      innerHTML: "",
      href: "",
      download: "",
      children,
      classList: makeClassList(),
      isConnected: true,
      ownerDocument: doc,
      get className() {
        return rawClassName;
      },
      set className(val) {
        rawClassName = String(val ?? "");
        this.classList = makeClassList(rawClassName.split(/\s+/).filter(Boolean));
      },
      getAttribute(k) {
        return attrs.has(k) ? attrs.get(k) : null;
      },
      setAttribute(k, v) {
        attrs.set(k, String(v));
        if (k === "id") this.id = String(v);
        if (k === "class") {
          this.className = String(v);
        }
      },
      appendChild(ch) {
        children.push(ch);
        return ch;
      },
      prepend(ch) {
        children.unshift(ch);
        return ch;
      },
      remove() {
        this.isConnected = false;
      },
      focus() {
        focusedEl = this;
      },
      click() {
        for (const fn of listeners.get("click") || []) fn({ target: this, preventDefault() {} });
      },
      addEventListener(type, fn) {
        if (!listeners.has(type)) listeners.set(type, []);
        listeners.get(type).push(fn);
      },
      removeEventListener(type, fn) {
        const list = listeners.get(type) || [];
        listeners.set(type, list.filter((x) => x !== fn));
      },
      querySelector(sel) {
        return this.querySelectorAll(sel)[0] || null;
      },
      querySelectorAll(sel) {
        const out = [];
        const walk = (node) => {
          for (const ch of node.children || []) {
            if (sel === "button" && ch.tagName === "BUTTON") out.push(ch);
            if (sel.startsWith("[") && sel.endsWith("]")) {
              const attrName = sel.slice(1, -1);
              if (ch.getAttribute && ch.getAttribute(attrName) !== null) out.push(ch);
            }
            walk(ch);
          }
        };
        walk(this);
        return out;
      },
      getContext() {
        return null;
      },
      createElementNS(_ns, name) {
        return makeEl(name);
      },
    };
    return el;
  };

  const doc = {
    body: /** @type {any} */ (null),
    createElement: (tag) => makeEl(tag),
    createElementNS: (_ns, tag) => makeEl(tag),
    getElementById: () => null,
    querySelector(sel) {
      if (sel === "dialog[open]") return dialogOpen ? { tagName: "DIALOG" } : null;
      return null;
    },
    addEventListener(type, fn) {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(fn);
    },
    removeEventListener(type, fn) {
      const list = docListeners.get(type) || [];
      docListeners.set(type, list.filter((x) => x !== fn));
    },
    dispatch(type, ev) {
      for (const fn of [...(docListeners.get(type) || [])]) fn(ev);
    },
    getFocused: () => focusedEl,
    setDialogOpen: (val) => {
      dialogOpen = val;
    },
  };
  doc.body = makeEl("body");
  return doc;
}

// 1) Toolbar com botão "Salvar cartão PNG" nos 4 slugs principais
const enabledHost = createFakeDom().createElement("div");
const enabledDoc = enabledHost.ownerDocument;
const barEnabled = mountCampoReportToolbar(enabledHost, {
  doc: enabledDoc,
  slug: "raio-x",
  title: "Raio-X do Produtor em 60s",
  category: "Diagnóstico, Terra & Clima",
  subtitle: "Resumo 60s",
  formEl: null,
  resultEl: null,
  getShareUrl: () => "https://vstiago.github.io/campo-br/raio-x/#s=m=5107925&a=50",
});
const enabledBtns = barEnabled.querySelectorAll("button");
assert.equal(enabledBtns.length, 5);
assert.equal(enabledBtns[4].textContent, "Salvar cartão PNG");
assert.equal(enabledBtns[4].getAttribute("data-report-action"), "share-card");
assert.ok(enabledBtns[4].getAttribute("title"));

for (const btn of enabledBtns) {
  assert.ok(btn.getAttribute("title"), `Botão sem title: ${btn.textContent}`);
  assert.ok(
    btn.getAttribute("data-report-action"),
    `Botão sem data-report-action: ${btn.textContent}`,
  );
}

// QR popover: aria-expanded + aria-controls + Escape fecha e devolve foco
const qrBtn = enabledBtns.find((b) => b.getAttribute("data-report-action") === "qr");
const qrBox = enabledHost.children.find((c) => c.classList.contains("share-qr-popover"));
assert.ok(qrBtn && qrBox);
assert.equal(qrBox.id, "share-qr-raio-x");
assert.equal(qrBtn.getAttribute("aria-controls"), "share-qr-raio-x");
assert.equal(qrBtn.getAttribute("aria-expanded"), "false");

qrBtn.click();
assert.equal(qrBox.classList.contains("is-hidden"), false);
assert.equal(qrBtn.getAttribute("aria-expanded"), "true");

// Com dialog aberto, Escape é ignorado
enabledDoc.setDialogOpen(true);
enabledDoc.dispatch("keydown", { key: "Escape", preventDefault() {} });
assert.equal(qrBox.classList.contains("is-hidden"), false);
assert.equal(qrBtn.getAttribute("aria-expanded"), "true");

// Sem dialog aberto, Escape fecha QR, reseta aria-expanded e restaura foco
enabledDoc.setDialogOpen(false);
let escPrevented = false;
enabledDoc.dispatch("keydown", {
  key: "Escape",
  preventDefault() {
    escPrevented = true;
  },
});
assert.equal(escPrevented, true);
assert.equal(qrBox.classList.contains("is-hidden"), true);
assert.equal(qrBtn.getAttribute("aria-expanded"), "false");
assert.equal(enabledDoc.getFocused(), qrBtn);

// 2) Toolbar sem botão PNG em slug não habilitado (ex.: calagem)
const disabledDoc = createFakeDom();
const disabledHost = disabledDoc.createElement("div");
const barDisabled = mountCampoReportToolbar(disabledHost, {
  doc: disabledDoc,
  slug: "calagem",
  title: "Calagem",
  formEl: null,
  resultEl: null,
  getShareUrl: () => "https://vstiago.github.io/campo-br/calagem/",
});
const disabledBtns = barDisabled.querySelectorAll("button");
assert.equal(disabledBtns.length, 4);
assert.ok(!disabledBtns.some((b) => b.getAttribute("data-report-action") === "share-card"));

// 3) bindCampoKeyboardShortcuts
const sDoc = createFakeDom();
let activeTab = "hub";
let hubFocused = 0;
let paletteOpened = 0;
let popoversClosed = 0;
const cleanup = bindCampoKeyboardShortcuts({
  doc: sDoc,
  getActiveTab: () => activeTab,
  focusHubSearch: () => {
    hubFocused += 1;
  },
  openCommandPalette: () => {
    paletteOpened += 1;
  },
  closePopovers: () => {
    popoversClosed += 1;
    return true;
  },
});

const fireKey = (key, extra = {}) => {
  let prevented = false;
  sDoc.dispatch("keydown", {
    key,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    defaultPrevented: false,
    target: {
      tagName: "BODY",
      isContentEditable: false,
      getAttribute: () => null,
      closest: () => null,
    },
    preventDefault() {
      prevented = true;
    },
    ...extra,
  });
  return prevented;
};

assert.equal(fireKey("/"), true);
assert.equal(hubFocused, 1);
assert.equal(paletteOpened, 0);

activeTab = "funrural";
assert.equal(fireKey("/"), true);
assert.equal(paletteOpened, 1);

// Ignora campos editáveis e modificadores
for (const tagName of ["INPUT", "TEXTAREA", "SELECT"]) {
  assert.equal(
    fireKey("/", {
      target: {
        tagName,
        isContentEditable: false,
        getAttribute: () => null,
        closest: () => null,
      },
    }),
    false,
  );
}
assert.equal(
  fireKey("/", {
    target: {
      tagName: "DIV",
      isContentEditable: true,
      getAttribute: () => "true",
      closest: () => null,
    },
  }),
  false,
);
assert.equal(fireKey("/", { ctrlKey: true }), false);
assert.equal(fireKey("/", { metaKey: true }), false);
assert.equal(fireKey("/", { altKey: true }), false);
assert.equal(paletteOpened, 1);

// Ignora com dialog aberto
sDoc.setDialogOpen(true);
assert.equal(fireKey("/"), false);
assert.equal(fireKey("Escape"), false);
assert.equal(paletteOpened, 1);
assert.equal(popoversClosed, 0);

// Escape fecha popovers sem dialog
sDoc.setDialogOpen(false);
assert.equal(fireKey("Escape"), true);
assert.equal(popoversClosed, 1);

// Cleanup remove listeners
cleanup();
assert.equal(fireKey("/"), false);
assert.equal(fireKey("Escape"), false);
assert.equal(paletteOpened, 1);
assert.equal(popoversClosed, 1);

console.log("OK_TOOLBAR_AND_SHORTCUTS");
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True
    )
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "OK_TOOLBAR_AND_SHORTCUTS" in proc.stdout


def test_styles_contrast_and_a11y_media_queries() -> None:
    css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")

    match = re.search(
        r"\.emergency-link:hover,\s*\.emergency-link:focus-visible\s*\{([^}]+)\}",
        css,
    )
    assert match is not None, "Regra .emergency-link:hover/.emergency-link:focus-visible ausente"
    block = match.group(1)
    assert "background: var(--civic-green-btn);" in block
    assert "border-color: var(--civic-green-btn);" in block
    assert "background: var(--accent);" not in block

    assert "@media (prefers-contrast: more)" in css
    assert "@media (forced-colors: active)" in css
    assert "@media (prefers-reduced-motion: reduce)" in css


def test_no_web_storage_regression_in_shell_modules() -> None:
    for rel in (
        "web/js/app.js",
        "web/js/session-share.js",
        "web/js/panel-enhancer.js",
        "web/js/reactive-shell.js",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "localStorage" not in text, f"Regressão de localStorage em {rel}"
        assert "sessionStorage" not in text, f"Regressão de sessionStorage em {rel}"
