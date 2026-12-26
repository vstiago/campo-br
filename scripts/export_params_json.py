"""Exporta as tabelas normativas TOML para ``web/data/params.json`` de forma determinística."""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from decimal import Decimal
from pathlib import Path

from campo_br.params import load_all_parameter_versions, load_pgpm_pgpaf_params

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT_DIR / "web" / "data" / "params.json"


def _assert_no_json_floats(obj: object, path: str = "$") -> None:
    """Garante que nenhum valor monetário, alíquota ou área seja exportado como ``float``."""
    if isinstance(obj, float):
        raise TypeError(f"Float inesperado na exportação JSON em {path}: {obj!r}.")
    if isinstance(obj, dict):
        for key, value in obj.items():
            _assert_no_json_floats(value, f"{path}.{key}")
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            _assert_no_json_floats(value, f"{path}[{idx}]")


def _decimal_default(value: object) -> str:
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Tipo não serializável para JSON: {type(value).__name__}.")


def render_params_json() -> str:
    """Serializa todas as versões normativas TOML em JSON determinístico."""
    versions = load_all_parameter_versions()
    pgpm_pgpaf = load_pgpm_pgpaf_params()
    payload = {
        "generated_from": "src/campo_br/data/*.toml",
        "pgpm_pgpaf": pgpm_pgpaf.model_dump(mode="json"),
        "versions": [item.model_dump(mode="json") for item in versions],
    }
    _assert_no_json_floats(payload)
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            default=_decimal_default,
        )
        + "\n"
    )


def _sync_target(output_path: Path, expected: str, *, check: bool) -> int:
    if check:
        if not output_path.is_file():
            print(
                f"ERRO: {output_path} não existe. Execute: "
                "uv run python scripts/export_params_json.py",
                file=sys.stderr,
            )
            return 1
        actual = output_path.read_text(encoding="utf-8")
        if actual != expected:
            diff = "".join(
                difflib.unified_diff(
                    actual.splitlines(keepends=True),
                    expected.splitlines(keepends=True),
                    fromfile=str(output_path),
                    tofile="expected (from TOML)",
                )
            )
            print(
                f"ERRO: {output_path} está desatualizado em relação às tabelas TOML:\n{diff}",
                file=sys.stderr,
            )
            return 1
        print(f"OK: {output_path} está sincronizado com src/campo_br/data/*.toml.")
        return 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(expected, encoding="utf-8")
    print(f"Gerado: {output_path} ({len(expected.encode('utf-8'))} bytes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Exporta tabelas normativas TOML para web/data/params.json."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Caminho do arquivo JSON de saída (padrão: web/data/params.json).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verifica sem sobrescrever se o arquivo existente está sincronizado byte a byte.",
    )
    args = parser.parse_args(argv)
    return _sync_target(args.output, render_params_json(), check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
