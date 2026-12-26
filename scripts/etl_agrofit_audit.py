"""Auditor estrito de schema CSV do dataset AGROFIT (MAPA, CC-BY).

Conformidade legal (`Lei nº 14.785/2023` / ADR-002):
- Aceita exclusivamente a allowlist das 15 colunas regulatórias oficiais de
  ``agrofitprodutosformulados.csv``.
- **Falha fechado** se aparecer qualquer coluna proibida relacionada a prescrição,
  dose, posologia, recomendação, carência, receita ou intervalo de segurança.
- Recusa symlinks (``O_NOFOLLOW`` + verificação ``S_ISREG``).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
import unicodedata
from pathlib import Path
from typing import Any

from campo_br.catalog._fs import read_prefix_nofollow

ALLOWED_AGROFIT_COLUMNS: frozenset[str] = frozenset(
    {
        "NR_REGISTRO",
        "MARCA_COMERCIAL",
        "FORMULACAO",
        "INGREDIENTE_ATIVO",
        "TITULAR_DE_REGISTRO",
        "CLASSE",
        "MODO_DE_ACAO",
        "CULTURA",
        "PRAGA_NOME_CIENTIFICO",
        "PRAGA_NOME_COMUM",
        "EMPRESA_PAIS_TIPO",
        "CLASSE_TOXICOLOGICA",
        "CLASSE_AMBIENTAL",
        "ORGANICOS",
        "SITUACAO",
    }
)

FORBIDDEN_COLUMN_TOKENS: tuple[str, ...] = (
    "DOSE",
    "DOSAGEM",
    "POSOLOGIA",
    "RECOMENDACAO",
    "CARENCIA",
    "RECEITA",
    "INTERVALO_SEGURANCA",
    "INTERVALO_DE_SEGURANCA",
    "MISTURA",
    "BULA",
    "CALDA",
    "REENTRADA",
)

MAX_HEADER_READ_BYTES = 1024 * 1024


def _normalize_col(raw: str) -> str:
    cleaned = raw.strip().lstrip("\ufeff")
    decomposed = unicodedata.normalize("NFKD", cleaned)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return ascii_only.upper().replace(" ", "_")


def _read_header_bytes_nofollow(path: Path, max_bytes: int = MAX_HEADER_READ_BYTES) -> bytes:
    return read_prefix_nofollow(path, max_bytes)


def audit_agrofit_header(header_line_or_csv: str) -> dict[str, Any]:
    """Audita o cabeçalho CSV do AGROFIT falhando fechado fora da allowlist regulatória."""
    first_line = header_line_or_csv.splitlines()[0] if header_line_or_csv.strip() else ""
    if not first_line:
        raise ValueError("Cabeçalho CSV AGROFIT vazio.")

    delimiter = ";" if first_line.count(";") >= first_line.count(",") else ","
    reader = csv.reader(io.StringIO(first_line), delimiter=delimiter)
    raw_columns = next(reader, [])
    columns = [_normalize_col(col) for col in raw_columns if col.strip()]
    if not columns:
        raise ValueError("Nenhuma coluna encontrada no cabeçalho CSV AGROFIT.")

    seen: set[str] = set()
    duplicates: list[str] = []
    for col in columns:
        if col in seen:
            duplicates.append(col)
        seen.add(col)
    if duplicates:
        dup_list = ", ".join(sorted(set(duplicates)))
        raise ValueError(f"Coluna(s) duplicada(s) no cabeçalho CSV AGROFIT: {dup_list}.")

    forbidden_hits: list[str] = []
    for col in columns:
        for token in FORBIDDEN_COLUMN_TOKENS:
            if token in col:
                forbidden_hits.append(col)
                break
    if forbidden_hits:
        raise ValueError(
            "Coluna(s) prescritiva(s) proibida(s) detectada(s) no AGROFIT "
            f"(Lei nº 14.785/2023 / ADR-002): {', '.join(sorted(set(forbidden_hits)))}."
        )

    unexpected = sorted(set(columns) - ALLOWED_AGROFIT_COLUMNS)
    if unexpected:
        raise ValueError(
            f"Coluna(s) fora da allowlist estrita do AGROFIT: {', '.join(unexpected)}."
        )

    missing = sorted(ALLOWED_AGROFIT_COLUMNS - set(columns))
    return {
        "status": "ok",
        "delimiter": delimiter,
        "columns_count": len(columns),
        "columns": columns,
        "missing_allowed_columns": missing,
    }


def audit_agrofit_file(path: Path) -> dict[str, Any]:
    """Lê apenas o início do arquivo CSV com ``O_NOFOLLOW`` e audita seu cabeçalho."""
    raw = _read_header_bytes_nofollow(path)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return audit_agrofit_header(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audita cabeçalho CSV do AGROFIT contra allowlist estrita (ADR-002)."
    )
    parser.add_argument("--csv", required=True, type=Path, help="Arquivo CSV do AGROFIT.")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Saída JSON.")
    args = parser.parse_args(argv)

    try:
        report = audit_agrofit_file(args.csv)
    except ValueError as exc:
        print(f"ERRO [agrofit-audit]: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(
            f"OK [agrofit-audit]: {report['columns_count']} colunas permitidas "
            f"(faltando={len(report['missing_allowed_columns'])})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
