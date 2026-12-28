"""Configuração compartilhada de marcadores pytest para campo-br."""

from __future__ import annotations

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "smoke: testes E2E em navegador headless (Playwright Chromium) nas 27 rotas.",
    )
