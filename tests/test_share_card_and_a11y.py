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


def _relative_luminance(hex_color: str) -> float:
    cleaned = hex_color.lstrip("#")
    assert len(cleaned) == 6, f"Cor hex inválida: {hex_color!r}"
    channels = [int(cleaned[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _relative_luminance(fg_hex)
    l2 = _relative_luminance(bg_hex)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def test_share_card_export_and_rural_pii_guard_node() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import { base64UrlEncodeUtf8 } from "./web/vendor/ecobr/share-state-core.js";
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
        fillText(text) {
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
    body: { appendChild() {} },
    createElement(tag) {
      if (tag === "canvas") {
        const c = createMockCanvas(canvasOpts);
        canvases.push(c);
        return c;
      }
      if (tag === "a") {
        return {
          href: "",
          download: "",
          click() {
            downloads.push({ href: this.href, download: this.download });
          },
          remove() {},
        };
      }
      return { textContent: "", setAttribute() {}, appendChild() {}, remove() {} };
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
  return { textContent: "", querySelectorAll: () => nodes };
}

// 1) Exportação square nas 4 calculadoras alvo com filtragem de PII em KPIs e parágrafos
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
      ["KPI vazado", "CPF 123.456.789-01"],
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

  const canvas = doc.canvases[0];
  assert.equal(canvas.width, 1080);
  assert.equal(canvas.height, 1080);
  assert.ok(canvas.fillRectCalls.length > 5, "QR Code não desenhou módulos via fillRect");
  const drawnText = canvas.fillTextCalls.join(" | ");
  assert.ok(drawnText.includes("Indicador principal:"));
  assert.ok(drawnText.includes("Economia estimada:"));
  assert.ok(!drawnText.includes("KPI vazado"));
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

// 2) Formato landscape (1200x630)
{
  const doc = createMockDoc();
  const res = exportCampoShareCard({
    slug: "funrural",
    title: "FUNRURAL 2027",
    resultEl: makeResultEl([["Opção", "Folha"]]),
    shareUrl: "https://vstiago.github.io/campo-br/funrural/",
    format: "landscape",
    doc,
  });
  assert.equal(res.ok, true);
  assert.equal(doc.canvases[0].width, 1200);
  assert.equal(doc.canvases[0].height, 630);
}

// 3) Todos os vetores de bypass (metadados, slug, query/hash encoded, token s= cru e JSON b64)
const b64PiiKey = base64UrlEncodeUtf8(
  JSON.stringify({ slug: "funrural", fields: { cpf: "123.456.789-01" } }),
);
const b64RuralVal = base64UrlEncodeUtf8(
  JSON.stringify({
    slug: "funrural",
    fields: { nota: "MT-5107925-0123456789ABCDEF0123456789ABCDEF" },
  }),
);
const blockedCases = [
  ["CPF no título", { title: "Produtor 123.456.789-01" }],
  ["email no subtítulo", { subtitle: "contato@fazenda.com.br" }],
  ["CAR na categoria", { category: "MT-5107925-0123456789ABCDEF0123456789ABCDEF" }],
  ["CCIR na competência", { competencia: "CCIR 123.456.789.012-3" }],
  ["NIRF no aviso", { legalNotice: "NIRF 1.234.567-8" }],
  ["CAF no subtítulo", { subtitle: "SDW1234567890" }],
  ["matrícula no título", { title: "Matrícula nº 99887" }],
  ["coords privadas no subtítulo", { subtitle: "Local -15.7942, -47.8822" }],
  ["slug DAP", { slug: "SDW1234567890" }],
  ["slug CPF", { slug: "12345678901" }],
  ["slug CAR", { slug: "MT-5107925-0123456789ABCDEF0123456789ABCDEF" }],
  ["slug inválido", { slug: "funrural/../../x" }],
  ["CPF na URL", { shareUrl: "https://vstiago.github.io/campo-br/funrural/#s=12345678901" }],
  [
    "CNPJ alnum cru em s=",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#funrural&s=AB12CD34EF5678" },
  ],
  [
    "CAF cru em s=",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#funrural&s=CAF2026123456789" },
  ],
  [
    "NIRF cru em s=",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#funrural&s=NIRF12345678" },
  ],
  [
    "CCIR cru em s=",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#funrural&s=CCIR1234567890123" },
  ],
  [
    "MATRICULA crua em s=",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#funrural&s=MATRICULA12345" },
  ],
  [
    "email query encoded",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/?email=contato%40fazenda.com.br" },
  ],
  [
    "email hash encoded",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#contato%40fazenda.com.br" },
  ],
  [
    "CAR percent-encoded em s=",
    {
      shareUrl:
        "https://vstiago.github.io/campo-br/funrural/#funrural&s=" +
        "MT%2D5107925%2D0123456789ABCDEF0123456789ABCDEF",
    },
  ],
  [
    "coords query encoded",
    { shareUrl: "https://vstiago.github.io/campo-br/raio-x/?q=-12.5425%2C%20-55.7211" },
  ],
  [
    "ecobr-v1 JSON com chave proibida",
    { shareUrl: `https://vstiago.github.io/campo-br/funrural/#funrural&s=${b64PiiKey}` },
  ],
  [
    "ecobr-v1 JSON com CAR no valor",
    { shareUrl: `https://vstiago.github.io/campo-br/funrural/#funrural&s=${b64RuralVal}` },
  ],
  [
    "CAR com %73%3D",
    {
      shareUrl:
        "https://vstiago.github.io/campo-br/funrural/#funrural&%73%3D" +
        "MT-5107925-0123456789ABCDEF0123456789ABCDEF",
    },
  ],
  [
    "CNPJ alnum com %73%3D",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#funrural&%73%3DAB12CD34EF5678" },
  ],
  [
    "ecobr-v1 com %73%3D",
    { shareUrl: `https://vstiago.github.io/campo-br/funrural/#funrural&%73%3D${b64PiiKey}` },
  ],
  [
    "CAF com s%3D",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/#funrural&s%3DCAF2026123456789" },
  ],
  [
    "ecobr-v1 com s%3D",
    { shareUrl: `https://vstiago.github.io/campo-br/funrural/#funrural&s%3D${b64PiiKey}` },
  ],
  [
    "ecobr-v1 com %26s%3D",
    { shareUrl: `https://vstiago.github.io/campo-br/funrural/#funrural%26s%3D${b64PiiKey}` },
  ],
  [
    "email query com %FF isolado",
    { shareUrl: "https://vstiago.github.io/campo-br/funrural/?x=%FF&e=contato%40fazenda.com.br" },
  ],
  [
    "email token com %FF isolado",
    {
      shareUrl:
        "https://vstiago.github.io/campo-br/funrural/#funrural&s=%FFcontato%40fazenda.com.br",
    },
  ],
  [
    "ecobr-v1 com %ZZ no final",
    { shareUrl: `https://vstiago.github.io/campo-br/funrural/#funrural&s=${b64PiiKey}%ZZ` },
  ],
  [
    "email triplamente encoded (%252540)",
    {
      shareUrl:
        "https://vstiago.github.io/campo-br/funrural/?e=contato%252540fazenda.com.br",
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

// 4) Falha limpa quando Canvas 2D está indisponível ou toDataURL falha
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
import {
  bindCampoKeyboardShortcuts,
  closeCampoPopovers,
} from "./web/js/reactive-shell.js";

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
  const allElements = [];

  const matchesSimple = (node, sel) => {
    if (sel === "button") return node.tagName === "BUTTON";
    if (sel === 'input[type="text"]') {
      return node.tagName === "INPUT" && node.getAttribute("type") === "text";
    }
    if (sel === ".share-qr-popover:not(.is-hidden)") {
      return node.classList.contains("share-qr-popover") && !node.classList.contains("is-hidden");
    }
    if (sel === ".muni-suggestions:not(.is-hidden)") {
      return node.classList.contains("muni-suggestions") && !node.classList.contains("is-hidden");
    }
    if (sel.startsWith('[aria-controls="') && sel.endsWith('"]')) {
      const target = sel.slice('[aria-controls="'.length, -2);
      return node.getAttribute("aria-controls") === target;
    }
    return false;
  };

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
      dataset: {},
      parentElement: null,
      children,
      classList: makeClassList(),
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
        if (k === "type") this.type = String(v);
        if (k === "class") this.className = String(v);
      },
      appendChild(ch) {
        ch.parentElement = this;
        children.push(ch);
        return ch;
      },
      prepend(ch) {
        ch.parentElement = this;
        children.unshift(ch);
        return ch;
      },
      remove() {},
      contains(target) {
        if (target === this) return true;
        return children.some((ch) => ch.contains?.(target));
      },
      closest(sel) {
        let cur = this;
        while (cur) {
          if (sel === ".muni-picker" && cur.classList.contains("muni-picker")) return cur;
          cur = cur.parentElement;
        }
        return null;
      },
      focus() {
        focusedEl = this;
        doc.activeElement = this;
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
            if (matchesSimple(ch, sel)) out.push(ch);
            walk(ch);
          }
        };
        walk(this);
        return out;
      },
      getContext() {
        return null;
      },
    };
    allElements.push(el);
    return el;
  };

  const doc = {
    body: /** @type {any} */ (null),
    activeElement: null,
    createElement: (tag) => makeEl(tag),
    createElementNS: (_ns, tag) => makeEl(tag),
    getElementById: () => null,
    querySelector(sel) {
      if (sel === "dialog[open]") return dialogOpen ? { tagName: "DIALOG" } : null;
      return this.querySelectorAll(sel)[0] || null;
    },
    querySelectorAll(sel) {
      return allElements.filter((n) => matchesSimple(n, sel));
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
    getListenerCount: (type) => (docListeners.get(type) || []).length,
    getFocused: () => focusedEl,
    setDialogOpen: (val) => {
      dialogOpen = val;
    },
  };
  doc.body = makeEl("body");
  return doc;
}

// 1) Toolbar com botão PNG nos 4 slugs principais e sem listener Escape duplicado no doc
const enabledDoc = createFakeDom();
const enabledHost = enabledDoc.createElement("div");
enabledDoc.body.appendChild(enabledHost);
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
assert.equal(enabledDoc.getListenerCount("keydown"), 0, "Toolbar não deve acumular keydown no doc");

const enabledBtns = barEnabled.querySelectorAll("button");
assert.equal(enabledBtns.length, 5);
assert.equal(enabledBtns[4].textContent, "Salvar cartão PNG");
assert.equal(enabledBtns[4].getAttribute("data-report-action"), "share-card");
for (const btn of enabledBtns) {
  assert.ok(btn.getAttribute("title"), `Botão sem title: ${btn.textContent}`);
  assert.ok(
    btn.getAttribute("data-report-action"),
    `Botão sem data-report-action: ${btn.textContent}`,
  );
}

// QR popover: role=region + aria-label + aria-expanded + aria-controls
const qrBtn = enabledBtns.find((b) => b.getAttribute("data-report-action") === "qr");
const qrBox = enabledHost.children.find((c) => c.classList.contains("share-qr-popover"));
assert.ok(qrBtn && qrBox);
assert.equal(qrBox.id, "share-qr-raio-x");
assert.equal(qrBox.getAttribute("role"), "region");
assert.ok(qrBox.getAttribute("aria-label"));
assert.equal(qrBtn.getAttribute("aria-controls"), "share-qr-raio-x");
assert.equal(qrBtn.getAttribute("aria-expanded"), "false");

// Atalho centralizado via bindCampoKeyboardShortcuts + closeCampoPopovers
const unbindToolbar = bindCampoKeyboardShortcuts({
  doc: enabledDoc,
  getActiveTab: () => "raio-x",
  closePopovers: () => closeCampoPopovers(enabledDoc),
});

qrBtn.focus();
qrBtn.click();
assert.equal(qrBox.classList.contains("is-hidden"), false);
assert.equal(qrBtn.getAttribute("aria-expanded"), "true");

// Toggle fecha via clique também
qrBtn.click();
assert.equal(qrBox.classList.contains("is-hidden"), true);
assert.equal(qrBtn.getAttribute("aria-expanded"), "false");

// Reabre e testa Escape com dialog aberto (ignorado) e depois fechado (restaura foco)
qrBtn.click();
enabledDoc.setDialogOpen(true);
enabledDoc.dispatch("keydown", { key: "Escape", preventDefault() {} });
assert.equal(qrBox.classList.contains("is-hidden"), false);
assert.equal(qrBtn.getAttribute("aria-expanded"), "true");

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

// Muni picker dropdown: closeCampoPopovers limpa aria-expanded e evita reabertura no focus
const picker = enabledDoc.createElement("div");
picker.className = "field muni-picker";
const muniInput = enabledDoc.createElement("input");
muniInput.setAttribute("type", "text");
muniInput.setAttribute("aria-expanded", "true");
const muniList = enabledDoc.createElement("ul");
muniList.className = "muni-suggestions";
const optBtn = enabledDoc.createElement("button");
muniList.appendChild(optBtn);
picker.appendChild(muniInput);
picker.appendChild(muniList);
enabledDoc.body.appendChild(picker);
optBtn.focus();
assert.equal(closeCampoPopovers(enabledDoc), true);
assert.equal(muniList.classList.contains("is-hidden"), true);
assert.equal(muniInput.getAttribute("aria-expanded"), "false");
assert.equal(muniInput.dataset.suppressFocusOpen, "1");
assert.equal(enabledDoc.getFocused(), muniInput);
unbindToolbar();

// 2) getShareUrl() === null bloqueia botão PNG com mensagem de status e sem download
const nullUrlDoc = createFakeDom();
const nullUrlHost = nullUrlDoc.createElement("div");
let downloadCount = 0;
const origCreate = nullUrlDoc.createElement;
nullUrlDoc.createElement = (tag) => {
  const node = origCreate(tag);
  if (tag === "a") {
    node.click = () => {
      downloadCount += 1;
    };
  }
  return node;
};
const barNullUrl = mountCampoReportToolbar(nullUrlHost, {
  doc: nullUrlDoc,
  slug: "funrural",
  title: "FUNRURAL 2027",
  formEl: null,
  resultEl: null,
  getShareUrl: () => null,
});
const pngBtnNull = barNullUrl
  .querySelectorAll("button")
  .find((b) => b.getAttribute("data-report-action") === "share-card");
assert.ok(pngBtnNull);
pngBtnNull.click();
const statusSpan = nullUrlHost.children.find((c) => c.classList.contains("report-status-msg"));
assert.ok(statusSpan && statusSpan.textContent.includes("indisponível"));
assert.equal(downloadCount, 0);

// 3) Toolbar sem botão PNG em slug não habilitado (ex.: calagem)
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

// 4) bindCampoKeyboardShortcuts: /, Escape, contenteditable case-insensitive & plaintext-only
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

for (const tagName of ["INPUT", "TEXTAREA", "SELECT"]) {
  assert.equal(
    fireKey("/", {
      target: { tagName, isContentEditable: false, getAttribute: () => null, closest: () => null },
    }),
    false,
  );
}
for (const ceVal of ["", "true", "TRUE", "plaintext-only"]) {
  assert.equal(
    fireKey("/", {
      target: {
        tagName: "DIV",
        isContentEditable: false,
        getAttribute: (k) => (k === "contenteditable" ? ceVal : null),
        closest: () => null,
      },
    }),
    false,
    `Deveria ignorar contenteditable=${ceVal}`,
  );
}
// contenteditable="inherit" com isContentEditable=false NÃO bloqueia atalho /
assert.equal(
  fireKey("/", {
    target: {
      tagName: "DIV",
      isContentEditable: false,
      getAttribute: (k) => (k === "contenteditable" ? "inherit" : null),
      closest: () => null,
    },
  }),
  true,
);
assert.equal(paletteOpened, 2);
assert.equal(fireKey("/", { ctrlKey: true }), false);
assert.equal(fireKey("/", { metaKey: true }), false);
assert.equal(fireKey("/", { altKey: true }), false);
assert.equal(paletteOpened, 2);

sDoc.setDialogOpen(true);
assert.equal(fireKey("/"), false);
assert.equal(fireKey("Escape"), false);
assert.equal(paletteOpened, 2);
assert.equal(popoversClosed, 0);

sDoc.setDialogOpen(false);
assert.equal(fireKey("Escape"), true);
assert.equal(popoversClosed, 1);

cleanup();
assert.equal(fireKey("/"), false);
assert.equal(fireKey("Escape"), false);
assert.equal(paletteOpened, 2);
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

    # Luminância WCAG AA calculada a partir dos tokens reais de web/styles.css
    dark_btn_match = re.search(r':root\[data-theme="dark"\]\s*\{([^}]+)\}', css)
    assert dark_btn_match is not None
    btn_hex_match = re.search(
        r"--civic-green-btn:\s*(#[0-9a-fA-F]{6})\s*;", dark_btn_match.group(1)
    )
    assert btn_hex_match is not None
    assert _contrast_ratio("#ffffff", btn_hex_match.group(1)) >= 4.5

    flat_dark_hc = re.search(
        r"@media\s*\(prefers-contrast:\s*more\)\s*and\s*\(prefers-color-scheme:\s*dark\)\s*\{([\s\S]*?)\n\}",
        css,
    )
    assert flat_dark_hc is not None, "Media query combinada prefers-contrast + dark ausente"
    ink_sec = re.search(r"--ink-secondary:\s*(#[0-9a-fA-F]{6})\s*;", flat_dark_hc.group(1))
    ink_muted = re.search(r"--ink-muted:\s*(#[0-9a-fA-F]{6})\s*;", flat_dark_hc.group(1))
    assert ink_sec is not None and ink_muted is not None
    assert _contrast_ratio(ink_sec.group(1), "#16202d") >= 7.0
    assert _contrast_ratio(ink_muted.group(1), "#16202d") >= 7.0

    assert "@media (prefers-contrast: more)" in css
    assert "@media (forced-colors: active)" in css
    assert "@media (prefers-reduced-motion: reduce)" in css

    sw_js = (ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    sw_match = re.search(r'const CACHE_NAME = "campo-br-v0\.7\.0-(\d+)";', sw_js)
    assert sw_match is not None and int(sw_match.group(1)) >= 5


def test_app_wiring_aria_provisional_and_no_web_storage() -> None:
    app_js = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert "LC nº 239/2026 prov., mar\u2013dez/2027" in app_js
    assert "bindHubSearchShortcuts" not in app_js
    assert "hubSearchBinding" not in app_js
    assert 'role: "combobox"' in app_js
    assert '"aria-autocomplete": "list"' in app_js
    assert '"aria-controls": listId' in app_js
    assert 'resolvedSlug === "hub" ? "Control+K Meta+K" : "Control+K Meta+K /"' in app_js

    for rel in (
        "web/js/app.js",
        "web/js/session-share.js",
        "web/js/panel-enhancer.js",
        "web/js/reactive-shell.js",
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "localStorage" not in text, f"Regressão de localStorage em {rel}"
        assert "sessionStorage" not in text, f"Regressão de sessionStorage em {rel}"
