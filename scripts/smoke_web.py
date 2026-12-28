"""Smoke visual/DOM automatizado (Playwright Chromium) nas 27 rotas em 375x812 e 1280x800."""

from __future__ import annotations

import argparse
import ast
import functools
import http.server
import importlib
import json
import re
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from os import PathLike
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
BUILD_WEB_PY = ROOT / "scripts" / "build_web.py"
CATALOG_UI_JS = ROOT / "web" / "js" / "catalog-ui.js"

VIEWPORTS: tuple[tuple[int, int], ...] = ((375, 812), (1280, 800))
DARK_MODE_ROUTES: tuple[str, ...] = ("/", "/raio-x/")

MIME_TYPES: dict[str, str] = {
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".xml": "application/xml; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".gz": "application/gzip",
}

# Nota WCAG 2.5.8: links inline em prosa/citações dentro de <p>/<details> seguem exceção inline.
TOUCH_36_SELECTOR = (
    'button, input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), '
    'select, textarea, summary, [role="button"], [role="tab"], .brand-group, .checkbox-row, '
    ".eco-pill, .emergency-link, .hub-card, .triage-card, "
    ".tool-directory-list a, .eco-footer-links a, .btn-primary, .btn-secondary, "
    ".icon-btn, .eco-util-btn, .hub-pill-btn, .mode-toggle-btn, .track-btn, .eco-dialog-close"
)
TOUCH_44_MOBILE_SELECTOR = (
    ".btn-primary, .btn-secondary, .hub-search-input, .triage-card, "
    '.field input:not([type="checkbox"]):not([type="radio"]), .field select'
)

_CSP_INIT_SCRIPT = r"""
window.__campoCspViolations = [];
document.addEventListener("securitypolicyviolation", (ev) => {
  window.__campoCspViolations.push(
    `${ev.violatedDirective || ev.effectiveDirective}: ${ev.blockedURI || "inline"}`
  );
});
"""

_INSPECT_DOM_JS = r"""
({ isHub, isMobile, touch36Sel, touch44Sel }) => {
  const docEl = document.documentElement;
  const body = document.body;
  const clientWidth = docEl.clientWidth;
  const overflow = {
    docScrollWidth: docEl.scrollWidth,
    bodyScrollWidth: body ? body.scrollWidth : 0,
    clientWidth,
  };

  function isActuallyVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    if (el.closest("[hidden], dialog:not([open]), .is-hidden, .sr-only, .skip-link")) {
      return false;
    }
    const closedDetails = el.closest("details:not([open])");
    if (closedDetails) {
      const summary = closedDetails.querySelector(":scope > summary");
      if (!summary || (el !== summary && !summary.contains(el))) return false;
    }
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const cs = getComputedStyle(cur);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.visibility === "collapse") {
        return false;
      }
      if (cs.clip === "rect(0px, 0px, 0px, 0px)") return false;
      cur = cur.parentElement;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 1 && rect.height > 1;
  }

  function describeEl(el) {
    const tag = el.tagName.toLowerCase();
    const id = el.id ? `#${el.id}` : "";
    const cls =
      typeof el.className === "string" && el.className.trim()
        ? "." + el.className.trim().split(/\s+/).slice(0, 3).join(".")
        : "";
    const label = (el.textContent || el.getAttribute("aria-label") || el.getAttribute("name") || "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 48);
    return { selector: `${tag}${id}${cls}`, text: label };
  }

  const touchViolations = [];
  const checkTargets = (selector, minSize, tier) => {
    const nodes = document.querySelectorAll(selector);
    for (const el of nodes) {
      if (!isActuallyVisible(el)) continue;
      const rect = el.getBoundingClientRect();
      if (rect.height + 0.25 < minSize || rect.width + 0.25 < minSize) {
        const info = describeEl(el);
        touchViolations.push({
          tier,
          minSize,
          selector: info.selector,
          text: info.text,
          width: Math.round(rect.width * 10) / 10,
          height: Math.round(rect.height * 10) / 10,
        });
      }
    }
  };

  checkTargets(touch36Sel, 36, "min36");
  if (isMobile) {
    checkTargets(touch44Sel, 44, "mobile44");
  }

  const appPanels = document.getElementById("app-panels");
  const hubView = document.getElementById("hub-view");
  const splitGrid = appPanels ? appPanels.querySelector(".split-grid") : null;
  const resultSheet = appPanels ? appPanels.querySelector(".result-sheet") : null;
  const hubSearch =
    document.getElementById("hub-search-input") || document.getElementById("hub-search");

  let computedBodyLen = 0;
  if (resultSheet) {
    const resultArea = resultSheet.querySelector(".result-area");
    if (resultArea) {
      computedBodyLen = (resultArea.textContent || "").replace(/\s+/g, " ").trim().length;
    } else {
      for (const child of Array.from(resultSheet.children)) {
        if (
          child.classList.contains("sheet-header") ||
          child.classList.contains("report-toolbar-host")
        ) {
          continue;
        }
        computedBodyLen += (child.textContent || "").replace(/\s+/g, " ").trim().length;
      }
    }
  }

  const bodyText = (body?.innerText || body?.textContent || "").replace(/\s+/g, " ").trim();
  const bodyBg = body ? getComputedStyle(body).backgroundColor : "";
  const cspViolations = Array.isArray(window.__campoCspViolations)
    ? window.__campoCspViolations
    : [];

  return {
    overflow,
    touchViolations,
    isHub,
    hasLoadingText: bodyText.includes("Carregando parâmetros"),
    bodyBg,
    cspViolations,
    hubVisible: Boolean(hubView && isActuallyVisible(hubView)),
    hubCardCount: hubView ? hubView.querySelectorAll(".hub-card").length : 0,
    triageCardCount: hubView ? hubView.querySelectorAll(".triage-card").length : 0,
    hubSearchVisible: Boolean(hubSearch && isActuallyVisible(hubSearch)),
    splitGridVisible: Boolean(splitGrid && isActuallyVisible(splitGrid)),
    resultSheetVisible: Boolean(resultSheet && isActuallyVisible(resultSheet)),
    computedBodyLen,
    errorAlerts: document.querySelectorAll(".alert-box.is-error").length,
    piiBanners: document.querySelectorAll(".pii-error-banner").length,
  };
}
"""

_SANDBOX_ERR_RE = re.compile(r"sandbox|suid|zygote|no-sandbox", re.IGNORECASE)
_RGB_RE = re.compile(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)")


@dataclass(frozen=True, slots=True)
class SmokeViolation:
    route: str
    viewport: str
    color_scheme: str
    kind: str
    detail: str


@dataclass(slots=True)
class SmokeReport:
    routes_checked: int = 0
    checks_run: int = 0
    dark_checks_run: int = 0
    violations: list[SmokeViolation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.violations) == 0


def relative_luminance_from_rgb(css_color: str) -> float:
    """Calcula luminância relativa WCAG a partir de uma cor CSS `rgb(...)`/`rgba(...)`."""
    match = _RGB_RE.search(css_color.strip())
    if match is None:
        raise ValueError(f"Formato de cor CSS inesperado: {css_color!r}")
    channels = [int(match.group(i)) / 255.0 for i in (1, 2, 3)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def discover_routes(build_web_path: Path = BUILD_WEB_PY) -> tuple[str, ...]:
    """Lê os slugs de `ROUTES` em `scripts/build_web.py` via AST (sem depender de `ecobr_kit`)."""
    source = build_web_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(build_web_path))
    slugs: list[str] = []
    for node in tree.body:
        target_name = ""
        value_node: ast.expr | None = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value_node = node.value
        elif (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            target_name = node.targets[0].id
            value_node = node.value
        if target_name != "ROUTES" or not isinstance(value_node, ast.Tuple):
            continue
        for elt in value_node.elts:
            if not isinstance(elt, ast.Call):
                continue
            for kw in elt.keywords:
                if (
                    kw.arg == "slug"
                    and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)
                ):
                    slugs.append(kw.value.value)
        break
    if not slugs:
        raise RuntimeError(f"Não foi possível extrair ROUTES de {build_web_path}")
    return ("/", *(f"/{slug}/" for slug in slugs))


def discover_triage_count(catalog_path: Path = CATALOG_UI_JS) -> int:
    """Extrai a quantidade de `HUB_TRIAGE_SHORTCUTS` diretamente de `web/js/catalog-ui.js`."""
    text = catalog_path.read_text(encoding="utf-8")
    match = re.search(
        r"export\s+const\s+HUB_TRIAGE_SHORTCUTS\s*=\s*Object\.freeze\(\s*\[(.*?)\n\]\);",
        text,
        re.DOTALL,
    )
    if match is None:
        raise RuntimeError(f"HUB_TRIAGE_SHORTCUTS não encontrado em {catalog_path}")
    ids = re.findall(r'\bid\s*:\s*"([^"]+)"', match.group(1))
    if not ids:
        raise RuntimeError(f"Nenhum atalho de triagem encontrado em {catalog_path}")
    return len(ids)


class _QuietWebHandler(http.server.SimpleHTTPRequestHandler):
    def guess_type(self, path: str | PathLike[str]) -> str:
        ext = Path(path).suffix.lower()
        if ext in MIME_TYPES:
            return MIME_TYPES[ext]
        return super().guess_type(path)

    def log_message(self, format: str, *args: object) -> None:
        return


@contextmanager
def serve_web_dir(web_dir: Path = WEB_DIR) -> Iterator[str]:
    handler = functools.partial(_QuietWebHandler, directory=str(web_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def load_playwright_sync_api() -> Any:
    """Importa `playwright.sync_api` dinamicamente para manter mypy estrito sem a lib no venv."""
    return importlib.import_module("playwright.sync_api")


def _launch_chromium(pw: Any) -> Any:
    try:
        return pw.chromium.launch(headless=True)
    except Exception as exc:
        if not _SANDBOX_ERR_RE.search(str(exc)):
            raise
        print(
            f"[smoke_web] aviso: falha de sandbox ao iniciar Chromium ({exc}); "
            "tentando novamente com --no-sandbox.",
            file=sys.stderr,
        )
        return pw.chromium.launch(headless=True, args=["--no-sandbox"])


def _check_single_view(
    *,
    browser: Any,
    base_url: str,
    route: str,
    width: int,
    height: int,
    color_scheme: str,
    expected_hub_cards: int,
    expected_triage_cards: int,
    light_body_luminance: float | None = None,
) -> tuple[list[SmokeViolation], float | None]:
    vp_label = f"{width}x{height}"
    violations: list[SmokeViolation] = []
    console_errors: list[str] = []
    page_errors: list[str] = []
    http_errors: list[str] = []
    external_requests: list[str] = []
    local_request_failures: list[str] = []

    context = browser.new_context(
        viewport={"width": width, "height": height},
        color_scheme=color_scheme,
        service_workers="block",
    )
    try:
        page = context.new_page()
        page.add_init_script(_CSP_INIT_SCRIPT)

        def handle_route(pw_route: Any) -> None:
            url_str = str(pw_route.request.url)
            parsed = urlparse(url_str)
            if parsed.scheme in ("data", "blob") or parsed.hostname in ("127.0.0.1", "localhost"):
                pw_route.continue_()
            else:
                external_requests.append(url_str)
                pw_route.abort()

        page.route("**/*", handle_route)
        page.on(
            "console",
            lambda msg: console_errors.append(str(msg.text)) if msg.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        def handle_response(resp: Any) -> None:
            parsed = urlparse(str(resp.url))
            if parsed.hostname in ("127.0.0.1", "localhost") and int(resp.status) >= 400:
                http_errors.append(f"{resp.status} {resp.url}")

        def handle_request_failed(req: Any) -> None:
            parsed = urlparse(str(req.url))
            if parsed.hostname in ("127.0.0.1", "localhost"):
                failure = getattr(req, "failure", None) or "request failed"
                local_request_failures.append(f"{failure} {req.url}")

        page.on("response", handle_response)
        page.on("requestfailed", handle_request_failed)

        page.goto(f"{base_url}{route}", wait_until="domcontentloaded", timeout=15000)

        is_hub = route == "/"
        if is_hub:
            page.wait_for_function(
                """() => {
                  const hub = document.getElementById('hub-view');
                  return Boolean(hub && hub.querySelectorAll('.hub-card').length >= 1);
                }""",
                timeout=10000,
            )
        else:
            page.wait_for_function(
                """() => {
                  const text = document.body?.innerText || '';
                  if (text.includes('Carregando parâmetros')) return false;
                  const panels = document.getElementById('app-panels');
                  if (!panels) return false;
                  const sheet = panels.querySelector('.result-sheet');
                  if (!sheet) return false;
                  const area = sheet.querySelector('.result-area');
                  if (area) return (area.textContent || '').trim().length > 10;
                  let len = 0;
                  for (const ch of Array.from(sheet.children)) {
                    if (
                      ch.classList.contains('sheet-header') ||
                      ch.classList.contains('report-toolbar-host')
                    ) continue;
                    len += (ch.textContent || '').trim().length;
                  }
                  return len > 10;
                }""",
                timeout=10000,
            )
        page.wait_for_timeout(200)

        data: dict[str, Any] = page.evaluate(
            _INSPECT_DOM_JS,
            {
                "isHub": is_hub,
                "isMobile": width <= 640,
                "touch36Sel": TOUCH_36_SELECTOR,
                "touch44Sel": TOUCH_44_MOBILE_SELECTOR,
            },
        )
    finally:
        context.close()

    for msg in console_errors:
        violations.append(SmokeViolation(route, vp_label, color_scheme, "console_error", msg))
    for msg in page_errors:
        violations.append(SmokeViolation(route, vp_label, color_scheme, "pageerror", msg))
    for msg in http_errors:
        violations.append(SmokeViolation(route, vp_label, color_scheme, "http_error", msg))
    for msg in local_request_failures:
        violations.append(SmokeViolation(route, vp_label, color_scheme, "request_failed", msg))
    for url_str in external_requests:
        violations.append(
            SmokeViolation(route, vp_label, color_scheme, "external_request", url_str)
        )
    for csp_msg in data["cspViolations"]:
        violations.append(SmokeViolation(route, vp_label, color_scheme, "csp_violation", csp_msg))

    body_lum: float | None = None
    body_bg = str(data.get("bodyBg") or "")
    try:
        body_lum = relative_luminance_from_rgb(body_bg)
    except ValueError:
        violations.append(
            SmokeViolation(
                route, vp_label, color_scheme, "dark_mode", f"background inválido: {body_bg!r}"
            )
        )
    if color_scheme == "dark" and body_lum is not None:
        if body_lum >= 0.15:
            violations.append(
                SmokeViolation(
                    route,
                    vp_label,
                    color_scheme,
                    "dark_mode",
                    f"fundo não escureceu (luminância={body_lum:.3f}, bg={body_bg})",
                )
            )
        if light_body_luminance is not None and abs(body_lum - light_body_luminance) < 0.2:
            violations.append(
                SmokeViolation(
                    route,
                    vp_label,
                    color_scheme,
                    "dark_mode",
                    (
                        f"fundo dark ({body_lum:.3f}) muito próximo do light "
                        f"({light_body_luminance:.3f})"
                    ),
                )
            )

    ov = data["overflow"]
    if int(ov["docScrollWidth"]) > int(ov["clientWidth"]):
        violations.append(
            SmokeViolation(
                route,
                vp_label,
                color_scheme,
                "overflow",
                (
                    f"documentElement.scrollWidth={ov['docScrollWidth']}"
                    f" > clientWidth={ov['clientWidth']}"
                ),
            )
        )
    if int(ov["bodyScrollWidth"]) > int(ov["clientWidth"]):
        violations.append(
            SmokeViolation(
                route,
                vp_label,
                color_scheme,
                "overflow",
                f"body.scrollWidth={ov['bodyScrollWidth']} > clientWidth={ov['clientWidth']}",
            )
        )

    if data["hasLoadingText"]:
        violations.append(
            SmokeViolation(
                route, vp_label, color_scheme, "render", "Texto 'Carregando parâmetros' persistiu"
            )
        )
    if is_hub:
        if not data["hubVisible"]:
            violations.append(
                SmokeViolation(route, vp_label, color_scheme, "render", "#hub-view oculto")
            )
        if int(data["hubCardCount"]) != expected_hub_cards:
            violations.append(
                SmokeViolation(
                    route,
                    vp_label,
                    color_scheme,
                    "render",
                    f"Esperado {expected_hub_cards} .hub-card, encontrado {data['hubCardCount']}",
                )
            )
        if int(data["triageCardCount"]) != expected_triage_cards:
            violations.append(
                SmokeViolation(
                    route,
                    vp_label,
                    color_scheme,
                    "render",
                    (
                        f"Esperado {expected_triage_cards} .triage-card, "
                        f"encontrado {data['triageCardCount']}"
                    ),
                )
            )
        if not data["hubSearchVisible"]:
            violations.append(
                SmokeViolation(
                    route,
                    vp_label,
                    color_scheme,
                    "render",
                    "Busca do hub (#hub-search-input) oculta",
                )
            )
    else:
        if not data["splitGridVisible"]:
            violations.append(
                SmokeViolation(route, vp_label, color_scheme, "render", ".split-grid oculto")
            )
        if not data["resultSheetVisible"]:
            violations.append(
                SmokeViolation(route, vp_label, color_scheme, "render", ".result-sheet oculto")
            )
        if int(data["computedBodyLen"]) <= 0:
            violations.append(
                SmokeViolation(
                    route, vp_label, color_scheme, "render", ".result-sheet sem conteúdo computado"
                )
            )

    if int(data["errorAlerts"]) > 0:
        violations.append(
            SmokeViolation(
                route,
                vp_label,
                color_scheme,
                "render",
                f"{data['errorAlerts']} .alert-box.is-error visível(is)",
            )
        )
    if int(data["piiBanners"]) > 0:
        violations.append(
            SmokeViolation(
                route,
                vp_label,
                color_scheme,
                "render",
                f"{data['piiBanners']} .pii-error-banner visível(is)",
            )
        )

    for tv in data["touchViolations"]:
        detail = (
            f"{tv['tier']} (<{tv['minSize']}px): {tv['selector']} "
            f"[{tv['width']}x{tv['height']}px] '{tv['text']}'"
        )
        violations.append(SmokeViolation(route, vp_label, color_scheme, "touch_target", detail))

    return violations, body_lum


def run_smoke_suite(
    *,
    web_dir: Path = WEB_DIR,
    routes: tuple[str, ...] | None = None,
    viewports: tuple[tuple[int, int], ...] = VIEWPORTS,
    dark_mode_routes: tuple[str, ...] = DARK_MODE_ROUTES,
) -> SmokeReport:
    target_routes = routes if routes is not None else discover_routes()
    expected_hub_cards = max(0, len(target_routes) - 1)
    expected_triage_cards = discover_triage_count()
    pw_mod = load_playwright_sync_api()
    report = SmokeReport(routes_checked=len(target_routes))
    light_lums: dict[tuple[str, int, int], float | None] = {}

    with serve_web_dir(web_dir) as base_url, pw_mod.sync_playwright() as pw:
        browser = _launch_chromium(pw)
        try:
            for route in target_routes:
                for width, height in viewports:
                    report.checks_run += 1
                    view_violations, lum = _check_single_view(
                        browser=browser,
                        base_url=base_url,
                        route=route,
                        width=width,
                        height=height,
                        color_scheme="light",
                        expected_hub_cards=expected_hub_cards,
                        expected_triage_cards=expected_triage_cards,
                    )
                    light_lums[(route, width, height)] = lum
                    report.violations.extend(view_violations)
            for route in dark_mode_routes:
                for width, height in viewports:
                    report.dark_checks_run += 1
                    view_violations, _ = _check_single_view(
                        browser=browser,
                        base_url=base_url,
                        route=route,
                        width=width,
                        height=height,
                        color_scheme="dark",
                        expected_hub_cards=expected_hub_cards,
                        expected_triage_cards=expected_triage_cards,
                        light_body_luminance=light_lums.get((route, width, height)),
                    )
                    report.violations.extend(view_violations)
        finally:
            browser.close()

    return report


def format_smoke_report(report: SmokeReport, *, as_json: bool = False) -> str:
    if as_json:
        payload = {
            "ok": report.ok,
            "routes_checked": report.routes_checked,
            "checks_run": report.checks_run,
            "dark_checks_run": report.dark_checks_run,
            "violation_count": len(report.violations),
            "violations": [asdict(v) for v in report.violations],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    lines = [
        f"Smoke Playwright: {report.routes_checked} rotas, "
        f"{report.checks_run} checks light + {report.dark_checks_run} checks dark — "
        f"{len(report.violations)} violação(ões)."
    ]
    for v in report.violations:
        lines.append(f"  [{v.kind}] {v.route} @ {v.viewport} ({v.color_scheme}): {v.detail}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke automatizado Playwright nas 27 rotas.")
    parser.add_argument("--json", action="store_true", help="Emite saída estruturada em JSON.")
    args = parser.parse_args(argv)
    report = run_smoke_suite()
    print(format_smoke_report(report, as_json=args.json))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
