"""Exporta as tabelas normativas TOML para ``web/data/params.json`` de forma determinística."""

from __future__ import annotations

import argparse
from pathlib import Path

from ecobr_kit.params_export import dump_canonical_json, sync_text_targets

from campo_br.params import load_all_parameter_versions, load_pgpm_pgpaf_params

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT_DIR / "web" / "data" / "params.json"


def render_params_json() -> str:
    """Serializa todas as versões normativas TOML em JSON determinístico."""
    versions = load_all_parameter_versions()
    pgpm_pgpaf = load_pgpm_pgpaf_params()
    payload = {
        "generated_from": "src/campo_br/data/*.toml",
        "pgpm_pgpaf": pgpm_pgpaf.model_dump(mode="json"),
        "versions": [item.model_dump(mode="json") for item in versions],
    }
    return dump_canonical_json(payload, indent=2, sort_keys=True, ensure_ascii=False)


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
    expected = render_params_json()
    rc = sync_text_targets(
        {args.output: expected},
        check=args.check,
        fix_hint="Execute: uv run python scripts/export_params_json.py",
    )
    if rc == 0:
        if args.check:
            print(f"OK: {args.output} está sincronizado com src/campo_br/data/*.toml.")
        else:
            print(f"Gerado: {args.output} ({len(expected.encode('utf-8'))} bytes)")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
