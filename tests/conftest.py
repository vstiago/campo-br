"""Configuração compartilhada de marcadores e staging de dados para campo-br."""

from __future__ import annotations

import pytest
from scripts.build_web import stage_web_data


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "smoke: testes E2E em navegador headless (Playwright Chromium) nas 27 rotas.",
    )


@pytest.fixture(scope="session", autouse=True)
def _stage_web_data_files() -> None:
    """Materializa as 10 cópias canônicas de src/campo_br/data/ em web/data/ antes dos testes."""
    stage_web_data()
