"""Testes de aritmética monetária exata (Decimal ROUND_HALF_UP) e empacotamento enxuto."""

from __future__ import annotations

import re
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from campo_br import __version__
from campo_br.core.money import (
    CEM,
    CENTAVOS,
    ZERO,
    format_brl,
    parse_decimal,
    quantize_brl,
    quantize_pct,
    to_cents,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_constants_and_version() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    assert Decimal("0.00") == ZERO
    assert Decimal("0.01") == CENTAVOS
    assert Decimal("100") == CEM


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (Decimal("1234.56"), Decimal("1234.56")),
        (100, Decimal("100")),
        ("1234.56", Decimal("1234.56")),
        ("1234,56", Decimal("1234.56")),
        ("1.234,56", Decimal("1234.56")),
        ("R$ 1.234,56", Decimal("1234.56")),
        ("-R$ 1.234,56", Decimal("-1234.56")),
        ("- R$ 1.234,56", Decimal("-1234.56")),
        ("R$ -1.234,56", Decimal("-1234.56")),
        ("-R$\u00a01.234,56", Decimal("-1234.56")),
        ("+R$ 250,00", Decimal("250.00")),
        ("  r$ 500,00  ", Decimal("500.00")),
        ("1,234.56", Decimal("1234.56")),
        ("-250,40", Decimal("-250.40")),
    ],
)
def test_parse_decimal_valid(raw: Decimal | int | str, expected: Decimal) -> None:
    assert parse_decimal(raw) == expected


@pytest.mark.parametrize("bad_value", [1.23, 0.0, True, False])
def test_parse_decimal_rejects_float_and_bool(bad_value: Any) -> None:
    with pytest.raises(TypeError):
        parse_decimal(bad_value)


@pytest.mark.parametrize(
    "bad_value",
    [
        "",
        "   ",
        "R$ ",
        "-R$ ",
        "-R$ -10",
        "+R$ -10",
        "--10",
        "1_000.00",
        "abc",
        "1,2,3",
        "NaN",
        "Infinity",
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_parse_decimal_rejects_invalid_or_non_finite(bad_value: Any) -> None:
    with pytest.raises(ValueError):
        parse_decimal(bad_value)


def test_parse_decimal_rejects_unsupported_type() -> None:
    with pytest.raises(TypeError):
        parse_decimal([1, 2])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # ROUND_HALF_UP difere de ROUND_HALF_EVEN nos empates .005 / .025
        (Decimal("1.005"), Decimal("1.01")),
        (Decimal("1.025"), Decimal("1.03")),
        (Decimal("2.505"), Decimal("2.51")),
        (Decimal("1.004"), Decimal("1.00")),
        (Decimal("-1.005"), Decimal("-1.01")),
        (Decimal("-0.0001"), Decimal("0.00")),
        ("1.234,565", Decimal("1234.57")),
    ],
)
def test_quantize_brl_half_up(raw: Decimal | int | str, expected: Decimal) -> None:
    result = quantize_brl(raw)
    assert result == expected
    assert not result.is_signed() or result != 0


def test_quantize_pct_half_up_and_places() -> None:
    assert quantize_pct(Decimal("1.765")) == Decimal("1.77")
    assert quantize_pct(Decimal("2.4150"), places=2) == Decimal("2.42")
    assert quantize_pct(Decimal("0.01765"), places=4) == Decimal("0.0177")
    assert quantize_pct(Decimal("10"), places=0) == Decimal("10")
    assert quantize_pct(Decimal("-0.001"), places=2) == Decimal("0.00")

    with pytest.raises(ValueError):
        quantize_pct(Decimal("1.5"), places=-1)


def test_to_cents_exact() -> None:
    assert to_cents(Decimal("1743.00")) == 174300
    assert to_cents("1.005") == 101
    assert to_cents("-0,01") == -1
    assert to_cents("0") == 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (Decimal("0"), "R$ 0,00"),
        (Decimal("1743"), "R$ 1.743,00"),
        (Decimal("3600000.00"), "R$ 3.600.000,00"),
        (Decimal("-1234.565"), "-R$ 1.234,57"),
        (Decimal("-0.001"), "R$ 0,00"),
    ],
)
def test_format_brl(raw: Decimal, expected: str) -> None:
    assert format_brl(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        Decimal("0"),
        Decimal("0.01"),
        Decimal("1234.56"),
        Decimal("3600000.00"),
        Decimal("-0.01"),
        Decimal("-1234.56"),
        Decimal("-1234.565"),
    ],
)
def test_format_brl_parse_decimal_round_trip(raw: Decimal) -> None:
    assert parse_decimal(format_brl(raw)) == quantize_brl(raw)


def test_pyproject_runtime_dependencies_exclude_heavy_packages() -> None:
    pyproject_path = REPO_ROOT / "pyproject.toml"
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))

    project = data["project"]
    assert project["version"] == __version__
    assert project["requires-python"] == ">=3.12"

    runtime_deps = [dep.lower() for dep in project["dependencies"]]
    forbidden_runtime = ("duckdb", "geopandas", "gdal", "fiona", "shapely", "rasterio", "openpyxl")
    for pkg in forbidden_runtime:
        assert not any(dep.startswith(pkg) for dep in runtime_deps), (
            f"Dependência pesada '{pkg}' não deve estar em [project].dependencies"
        )

    etl_deps = [dep.lower() for dep in project["optional-dependencies"]["etl"]]
    for expected_etl in ("httpx", "pypdf", "openpyxl", "duckdb"):
        assert any(dep.startswith(expected_etl) for dep in etl_deps)

    scripts = project["scripts"]
    assert scripts["campo-br"] == "campo_br.cli:main"
    assert scripts["campo-br-mcp"] == "campo_br.mcp_server:run_stdio_cli"
