"""Testes unitários e suíte Playwright @pytest.mark.smoke para scripts/smoke_web.py."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_module(name: str, rel_path: str) -> ModuleType:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_discover_routes_and_triage_count_match_sources() -> None:
    smoke_web = _load_module("smoke_web", "scripts/smoke_web.py")
    routes: tuple[str, ...] = smoke_web.discover_routes()
    assert len(routes) == 27
    assert routes[0] == "/"
    assert all(r.startswith("/") and r.endswith("/") for r in routes)
    assert len(set(routes)) == 27

    triage_count: int = smoke_web.discover_triage_count()
    assert triage_count == 6

    if importlib.util.find_spec("ecobr_kit") is not None:
        build_web = _load_module("build_web", "scripts/build_web.py")
        expected = ("/", *(f"/{r.slug}/" for r in build_web.ROUTES))
        assert routes == expected
        assert len(routes) - 1 == len(build_web.ROUTES)


def test_relative_luminance_helper_for_dark_mode() -> None:
    smoke_web = _load_module("smoke_web", "scripts/smoke_web.py")
    dark_lum = smoke_web.relative_luminance_from_rgb("rgb(15, 22, 32)")
    light_lum = smoke_web.relative_luminance_from_rgb("rgb(250, 247, 242)")
    rgba_lum = smoke_web.relative_luminance_from_rgb("rgba(0, 0, 0, 1)")

    assert dark_lum < 0.15
    assert light_lum > 0.5
    assert abs(light_lum - dark_lum) >= 0.2
    assert rgba_lum == 0.0

    with pytest.raises(ValueError, match="inesperado"):
        smoke_web.relative_luminance_from_rgb("transparent")


def test_format_smoke_report_text_and_json() -> None:
    smoke_web = _load_module("smoke_web", "scripts/smoke_web.py")

    clean = smoke_web.SmokeReport(routes_checked=27, checks_run=54, dark_checks_run=4)
    assert clean.ok is True
    text_ok = smoke_web.format_smoke_report(clean)
    assert "27 rotas" in text_ok
    assert "0 violação(ões)" in text_ok
    parsed_ok = json.loads(smoke_web.format_smoke_report(clean, as_json=True))
    assert parsed_ok["ok"] is True
    assert parsed_ok["violation_count"] == 0
    assert parsed_ok["violations"] == []

    bad = smoke_web.SmokeReport(
        routes_checked=1,
        checks_run=2,
        dark_checks_run=1,
        violations=[
            smoke_web.SmokeViolation(
                route="/raio-x/",
                viewport="375x812",
                color_scheme="light",
                kind="touch_target",
                detail="min36 (<36px): button.eco-util-btn.is-active [29.3x36px] 'A'",
            ),
            smoke_web.SmokeViolation(
                route="/delta-t-clima/",
                viewport="1280x800",
                color_scheme="light",
                kind="external_request",
                detail="https://api.open-meteo.com/v1/forecast",
            ),
            smoke_web.SmokeViolation(
                route="/",
                viewport="1280x800",
                color_scheme="dark",
                kind="csp_violation",
                detail="script-src-elem: https://example.com/bad.js",
            ),
        ],
    )
    assert bad.ok is False
    text_bad = smoke_web.format_smoke_report(bad)
    assert "[touch_target]" in text_bad
    assert "[external_request]" in text_bad
    assert "[csp_violation]" in text_bad
    assert "/raio-x/ @ 375x812 (light)" in text_bad
    parsed_bad = json.loads(smoke_web.format_smoke_report(bad, as_json=True))
    assert parsed_bad["ok"] is False
    assert parsed_bad["violation_count"] == 3
    assert {v["kind"] for v in parsed_bad["violations"]} == {
        "touch_target",
        "external_request",
        "csp_violation",
    }


@pytest.mark.smoke
def test_playwright_smoke_27_routes_mobile_desktop() -> None:
    smoke_web = _load_module("smoke_web", "scripts/smoke_web.py")
    require_smoke = os.environ.get("CAMPO_REQUIRE_SMOKE") == "1"

    if importlib.util.find_spec("playwright") is None:
        if require_smoke:
            pytest.fail("CAMPO_REQUIRE_SMOKE=1, mas 'playwright' não está instalado.")
        pytest.skip("Playwright não instalado neste ambiente (use --with playwright ou pyenv).")

    try:
        report = smoke_web.run_smoke_suite()
    except Exception as exc:
        if require_smoke:
            raise
        msg = str(exc)
        if "Executable doesn't exist" in msg or "playwright install" in msg:
            pytest.skip(f"Chromium do Playwright indisponível neste ambiente: {msg}")
        raise

    assert report.routes_checked == 27
    assert report.checks_run == 54
    assert report.dark_checks_run == 4
    assert report.ok, smoke_web.format_smoke_report(report)
