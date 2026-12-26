"""Conversor determinístico de CSV oficial do DOU (PGPAF/PGPM) para TOML validado.

Licenciamento:
Compila exclusivamente atos públicos oficiais do Diário Oficial da União
(Portarias SAF/MDA e MAPA). **Não** redistribui dumps comerciais restritos.
Todos os preços e bônus são gravados como strings decimais canônicas (zero ``float``)
e validados integralmente por ``PgpmPgpafCatalog`` antes da escrita com ``O_NOFOLLOW``.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import stat
import sys
import tomllib
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from campo_br.core.zero_pii import detect_pii_in_string
from campo_br.params import PgpmPgpafCatalog

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
MAX_INPUT_BYTES = 10 * 1024 * 1024


def _read_bytes_nofollow(path: Path, max_bytes: int = MAX_INPUT_BYTES) -> bytes:
    if path.is_symlink():
        raise ValueError(f"Symlink recusado por segurança: '{path}'.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"Falha ao abrir arquivo com O_NOFOLLOW '{path}': {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Destino não é arquivo regular: '{path}'.")
        if st.st_size > max_bytes:
            raise ValueError(f"Arquivo excede limite seguro ({max_bytes} bytes): '{path}'.")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Leitura excedeu limite seguro ({max_bytes} bytes): '{path}'.")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _write_bytes_nofollow(path: Path, data: bytes) -> None:
    if path.is_symlink():
        raise ValueError(f"Symlink recusado para escrita por segurança: '{path}'.")
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags, 0o644)
    except OSError as exc:
        raise ValueError(f"Falha ao gravar arquivo com O_NOFOLLOW '{path}': {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Destino de escrita não é arquivo regular: '{path}'.")
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
    finally:
        os.close(fd)


def _norm_decimal_str(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.replace("\u00a0", " ").strip()
    if not cleaned or cleaned.upper() in {"NSA", "N/A", "-", "NULL"}:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Valor decimal inválido no CSV oficial: {raw!r}.") from exc
    if not dec.is_finite():
        raise ValueError(f"Valor decimal não finito no CSV oficial: {raw!r}.")
    return format(dec, "f")


def _check_no_pii_text(value: str, field_name: str) -> str:
    cleaned = " ".join(value.split())
    if cleaned and detect_pii_in_string(cleaned) is not None:
        raise ValueError(f"Conteúdo rejeitado pela política Zero-PII em '{field_name}'.")
    return cleaned


def _check_no_pii_tree(node: object, path: str = "meta_json") -> None:
    if isinstance(node, str):
        _check_no_pii_text(node, path)
    elif isinstance(node, dict):
        for k, v in node.items():
            _check_no_pii_tree(v, f"{path}.{k}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _check_no_pii_tree(item, f"{path}[{idx}]")


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def parse_pgpaf_csv(text: str) -> list[dict[str, Any]]:
    """Converte CSV oficial do PGPAF (DOU) para lista de dicts validáveis por ``PgpaFEntry``."""
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return []
    entries: list[dict[str, Any]] = []
    for row in reader:
        norm = {k.strip().lstrip("\ufeff").lower(): (v or "").strip() for k, v in row.items() if k}
        produto = _check_no_pii_text(norm.get("produto", ""), "produto")
        uf = norm.get("uf", "").upper()
        unidade = _check_no_pii_text(norm.get("unidade", ""), "unidade")
        bonus = _norm_decimal_str(norm.get("bonus_pct") or norm.get("bonus"))
        if not produto or not uf or not unidade or bonus is None:
            continue
        item: dict[str, Any] = {
            "produto": produto,
            "uf": uf,
            "unidade": unidade,
            "bonus_pct": bonus,
        }
        pg = _norm_decimal_str(norm.get("preco_garantia"))
        pm = _norm_decimal_str(norm.get("preco_mercado"))
        if pg is not None:
            item["preco_garantia"] = pg
        if pm is not None:
            item["preco_mercado"] = pm
        nota = _check_no_pii_text(norm.get("nota", ""), "nota")
        if nota:
            item["nota"] = nota
        entries.append(item)
    return entries


def parse_pgpm_csv(text: str) -> list[dict[str, Any]]:
    """Converte CSV oficial da PGPM (DOU) para lista de dicts validáveis por ``PgpmEntry``."""
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return []
    entries: list[dict[str, Any]] = []
    for row in reader:
        norm = {k.strip().lstrip("\ufeff").lower(): (v or "").strip() for k, v in row.items() if k}
        produto = _check_no_pii_text(norm.get("produto", ""), "produto")
        regiao = _check_no_pii_text(norm.get("regiao", ""), "regiao")
        espec = _check_no_pii_text(norm.get("especificacao", "Padrão básico"), "especificacao")
        unidade = _check_no_pii_text(norm.get("unidade", ""), "unidade")
        p_ant = _norm_decimal_str(norm.get("preco_anterior"))
        p_min = _norm_decimal_str(norm.get("preco_minimo"))
        v_ini = norm.get("vigencia_inicio", "")
        v_fim = norm.get("vigencia_fim", "")
        portaria = _check_no_pii_text(norm.get("portaria", ""), "portaria")
        ufs_raw = norm.get("ufs", "")
        ufs = [u.strip().upper() for u in ufs_raw.replace("|", ",").split(",") if u.strip()]
        if not produto or not regiao or not p_ant or not p_min or not v_ini or not v_fim or not ufs:
            continue
        item: dict[str, Any] = {
            "produto": produto,
            "regiao": regiao,
            "especificacao": espec or "Padrão básico",
            "unidade": unidade,
            "preco_anterior": p_ant,
            "preco_minimo": p_min,
            "vigencia_inicio": date.fromisoformat(v_ini),
            "vigencia_fim": date.fromisoformat(v_fim),
            "portaria": portaria,
            "ufs": ufs,
        }
        nota = _check_no_pii_text(norm.get("nota", ""), "nota")
        if nota:
            item["nota"] = nota
        entries.append(item)
    return entries


def render_pgpm_pgpaf_toml(catalog: PgpmPgpafCatalog) -> str:
    """Renderiza ``PgpmPgpafCatalog`` em TOML canônico (strings decimais, zero float)."""
    lines: list[str] = [
        "# Parâmetros oficiais PGPAF e PGPM (gerado por scripts/etl_pgpm_pgpaf.py).",
        "# ZERO float: preços e bônus são strings decimais exatas com ponto.",
        "",
        "[meta]",
        f"version = {_toml_str(catalog.meta.version)}",
        f"effective_from = {catalog.meta.effective_from.isoformat()}",
        f"provisional = {'true' if catalog.meta.provisional else 'false'}",
        f"description = {_toml_str(catalog.meta.description)}",
        "legal_sources = [",
    ]
    for src in catalog.meta.legal_sources:
        lines.append(f"  {_toml_str(src)},")
    lines.extend(
        [
            "]",
            "",
            "[pgpaf_meta]",
            f"portaria = {_toml_str(catalog.pgpaf_meta.portaria)}",
            f"dou_publicacao = {_toml_str(catalog.pgpaf_meta.dou_publicacao)}",
            f"mes_referencia_precos = {_toml_str(catalog.pgpaf_meta.mes_referencia_precos)}",
            f"vigencia_inicio = {catalog.pgpaf_meta.vigencia_inicio.isoformat()}",
            f"vigencia_fim = {catalog.pgpaf_meta.vigencia_fim.isoformat()}",
            f"revoga = {_toml_str(catalog.pgpaf_meta.revoga)}",
            f"base_legal = {_toml_str(catalog.pgpaf_meta.base_legal)}",
            f"provisional = {'true' if catalog.pgpaf_meta.provisional else 'false'}",
            "",
        ]
    )

    for pf in catalog.pgpaf:
        lines.extend(
            [
                "[[pgpaf]]",
                f"produto = {_toml_str(pf.produto)}",
                f"uf = {_toml_str(pf.uf)}",
                f"unidade = {_toml_str(pf.unidade)}",
            ]
        )
        if pf.preco_garantia is not None:
            lines.append(f"preco_garantia = {_toml_str(format(pf.preco_garantia, 'f'))}")
        if pf.preco_mercado is not None:
            lines.append(f"preco_mercado = {_toml_str(format(pf.preco_mercado, 'f'))}")
        lines.append(f"bonus_pct = {_toml_str(format(pf.bonus_pct, 'f'))}")
        if pf.nota:
            lines.append(f"nota = {_toml_str(pf.nota)}")
        lines.append("")

    for pm in catalog.pgpm:
        ufs_toml = ", ".join(_toml_str(u) for u in pm.ufs)
        lines.extend(
            [
                "[[pgpm]]",
                f"produto = {_toml_str(pm.produto)}",
                f"regiao = {_toml_str(pm.regiao)}",
                f"especificacao = {_toml_str(pm.especificacao)}",
                f"unidade = {_toml_str(pm.unidade)}",
                f"preco_anterior = {_toml_str(format(pm.preco_anterior, 'f'))}",
                f"preco_minimo = {_toml_str(format(pm.preco_minimo, 'f'))}",
                f"vigencia_inicio = {pm.vigencia_inicio.isoformat()}",
                f"vigencia_fim = {pm.vigencia_fim.isoformat()}",
                f"portaria = {_toml_str(pm.portaria)}",
                f"ufs = [{ufs_toml}]",
            ]
        )
        if pm.nota:
            lines.append(f"nota = {_toml_str(pm.nota)}")
        lines.append("")

    rendered = "\n".join(lines).rstrip() + "\n"
    # Round-trip de validação garantida antes de devolver ao chamador.
    PgpmPgpafCatalog.model_validate(tomllib.loads(rendered))
    return rendered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Converte CSVs oficiais DOU de PGPAF/PGPM para TOML validado (zero float)."
    )
    parser.add_argument("--pgpaf-csv", required=True, type=Path, help="CSV oficial PGPAF.")
    parser.add_argument("--pgpm-csv", required=True, type=Path, help="CSV oficial PGPM.")
    parser.add_argument("--meta-json", required=True, type=Path, help="JSON com meta e pgpaf_meta.")
    parser.add_argument("--output", required=True, type=Path, help="Arquivo TOML de saída.")
    parser.add_argument(
        "--allowed-out-dir",
        type=Path,
        default=None,
        help="Diretório base permitido para saída (padrão: pai de --output).",
    )
    args = parser.parse_args(argv)

    allowed_root = (
        args.allowed_out_dir.resolve()
        if args.allowed_out_dir is not None
        else args.output.parent.resolve()
    )
    if not args.output.resolve().is_relative_to(allowed_root):
        print(
            f"ERRO: saída '{args.output}' está fora do diretório permitido '{allowed_root}'.",
            file=sys.stderr,
        )
        return 1

    try:
        pgpaf_text = _read_bytes_nofollow(args.pgpaf_csv).decode("utf-8-sig")
        pgpm_text = _read_bytes_nofollow(args.pgpm_csv).decode("utf-8-sig")
        meta_raw = json.loads(_read_bytes_nofollow(args.meta_json).decode("utf-8"))
        if not isinstance(meta_raw, dict):
            raise ValueError("meta_json deve ser um objeto JSON.")
        _check_no_pii_tree(meta_raw)

        catalog = PgpmPgpafCatalog.model_validate(
            {
                "meta": meta_raw["meta"],
                "pgpaf_meta": meta_raw["pgpaf_meta"],
                "pgpaf": parse_pgpaf_csv(pgpaf_text),
                "pgpm": parse_pgpm_csv(pgpm_text),
            }
        )
        rendered = render_pgpm_pgpaf_toml(catalog)
        _write_bytes_nofollow(args.output, rendered.encode("utf-8"))
    except ValidationError as exc:
        parts = [
            f"{'.'.join(str(p) for p in err.get('loc', ()))}: {err.get('msg', 'Inválido.')}"
            for err in exc.errors(include_input=False, include_url=False)
        ]
        msg = "; ".join(parts) if parts else "Falha de validação."
        print(f"ERRO [pgpm-pgpaf]: {msg}", file=sys.stderr)
        return 1
    except (ValueError, json.JSONDecodeError, csv.Error, KeyError) as exc:
        print(f"ERRO [pgpm-pgpaf]: {exc}", file=sys.stderr)
        return 1

    print(f"OK [pgpm-pgpaf]: pgpaf={len(catalog.pgpaf)} pgpm={len(catalog.pgpm)} -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
