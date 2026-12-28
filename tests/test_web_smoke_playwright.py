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


def test_discover_routes_matches_build_web() -> None:
    smoke_web = _load_module("smoke_web", "scripts/smoke_web.py")
    routes: tuple[str, ...] = smoke_web.discover_routes()
    assert len(routes) == 27
    assert routes[0] == "/"
    assert all(r.startswith("/") and r.endswith("/") for r in routes)
    assert len(set(routes)) == 27

    if importlib.util.find_spec("ecobr_kit") is not None:
        build_web = _load_module("build_web", "scripts/build_web.py")
        expected = ("/", *(f"/{r.slug}/" for r in build_web.ROUTES))
        assert routes == expected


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
        dark_checks_run=0,
        violations=[
            smoke_web.SmokeViolation(
                route="/raio-x/",
                viewport="375x812",
                color_scheme="light",
                kind="touch_target",
                detail="mobile44 (<44px): input#rx-area [300x41.9px] 'area_total_ha'",
            )
        ],
    )
    assert bad.ok is False
    text_bad = smoke_web.format_smoke_report(bad)
    assert "[touch_target]" in text_bad
    assert "/raio-x/ @ 375x812 (light)" in text_bad
    parsed_bad = json.loads(smoke_web.format_smoke_report(bad, as_json=True))
    assert parsed_bad["ok"] is False
    assert parsed_bad["violation_count"] == 1
    assert parsed_bad["violations"][0]["kind"] == "touch_target"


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
