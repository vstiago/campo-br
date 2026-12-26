"""ETL Zero-PII de editais abertos do PNCP voltados à agricultura familiar (PNAE/PAA).

Usa exclusivamente stdlib Python (``urllib`` com ``_NoRedirectHandler``, sem seguir
redirects, timeout curto e retries limitados). Apenas dados públicos institucionais
são persistidos (órgão comprador, UF, código IBGE, objeto truncado em 200 chars,
modalidade, data de encerramento, valor estimado e URL oficial). Zero CNPJ/CPF de
fornecedor, zero e-mail, zero telefone e zero nome de servidor.

Se a API pública do PNCP estiver indisponível ou bloqueada no ambiente, grava um
manifesto honesto com ``status = "aguardando_coleta"`` e ``shards = {}`` (nunca
inventa editais fictícios).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import stat
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from campo_br.catalog.municipios import search_municipios

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_WEB_OUT = ROOT_DIR / "web" / "data" / "pncp"
DEFAULT_PKG_MANIFEST = ROOT_DIR / "src" / "campo_br" / "data" / "pncp-manifest.json"

PNCP_PROPOSTA_URL = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta"
PNCP_SCHEMA_VERSION = "campo-br-pncp-v1"
PNCP_FONTE = "PNCP /api/consulta/v1/contratacoes/proposta"
BRT_TZ = ZoneInfo("America/Sao_Paulo")
USER_AGENT = "campo-br-pncp-rural/0.1 (+https://github.com/vstiago/campo-br)"

# 8 = Dispensa, 6 = Pregão Eletrônico, 9 = Inexigibilidade, 12 = Credenciamento
DEFAULT_MODALITIES: tuple[int, ...] = (8, 6, 12)
MAX_NOTICES_PER_UF = 200
MAX_OBJ_LENGTH = 200
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024

VALID_UFS: frozenset[str] = frozenset(
    {
        "AC",
        "AL",
        "AM",
        "AP",
        "BA",
        "CE",
        "DF",
        "ES",
        "GO",
        "MA",
        "MG",
        "MS",
        "MT",
        "PA",
        "PB",
        "PE",
        "PI",
        "PR",
        "RJ",
        "RN",
        "RO",
        "RR",
        "RS",
        "SC",
        "SE",
        "SP",
        "TO",
    }
)

_RURAL_KEYWORDS_RE = re.compile(
    r"\b("
    r"generos?\s+alimenticios?|"
    r"agricultura\s+familiar|"
    r"pnae|paa|"
    r"merenda\s+escolar|"
    r"alimentacao\s+escolar|"
    r"hortifrutigranjeiros?|hortifruti|"
    r"produtos?\s+organicos?|agroecologicos?|"
    r"aquisicao\s+de\s+alimentos|"
    r"pequenos?\s+produtores?\s+rurais?|"
    r"agricultores?\s+familiares?|"
    r"cesta\s+de\s+alimentos|"
    r"polpa\s+de\s+frutas?|verduras?|legumes?|tuberculos?"
    r")\b"
)

_EXCLUSION_KEYWORDS_RE = re.compile(
    r"\b("
    r"funerari\w*|translado|sepultamento|urna\w*\s+funerari\w*|"
    r"obras?|asfalt\w*|pavimentac\w*|"
    r"veicul\w*|combustiv\w*|"
    r"terceirizacao\s+de\s+preparo|"
    r"manuseio\s+e\s+distribuicao|"
    r"preparo\s+em\s+todas\s+as\s+fases"
    r")\b"
)

_CONTROLE_PNCP_RE = re.compile(r"^(\d{14})-1-(\d+)/(\d{4})$")
_ALLOWED_OFFICIAL_HOSTS = ("pncp.gov.br", "www.gov.br", "gov.br")

# Sanitização defensiva contra eventual PII textual dentro de objeto/razão social
_CPF_RE = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_CNPJ_RE = re.compile(r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?55\s*)?(?:\(\d{2}\)|\b\d{2}\b)\s*9?\d{4}[-\s]?\d{4}\b")

_MODALITY_LABELS: dict[int, tuple[str, str]] = {
    6: ("pregao", "Pregão Eletrônico"),
    8: ("dispensa", "Dispensa / Chamada Pública"),
    9: ("inexigibilidade", "Inexigibilidade"),
    12: ("credenciamento", "Credenciamento / Chamada Pública"),
}


class NonRetryablePncpError(RuntimeError):
    """Erro HTTP 400/422 de validação de parâmetro (não repetir)."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Bloqueia qualquer redirecionamento HTTP por segurança (zero SSRF)."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            f"Redirect bloqueado por segurança para {newurl}",
            headers,
            fp,
        )


def _normalize_text(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    ascii_only = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


def sanitize_text_pii(text: str) -> str:
    """Remove padrões acidentais de CPF, CNPJ, e-mail e telefone em texto público."""
    cleaned = _EMAIL_RE.sub("[removido]", text)
    cleaned = _CNPJ_RE.sub("[removido]", cleaned)
    cleaned = _CPF_RE.sub("[removido]", cleaned)
    cleaned = _PHONE_RE.sub("[removido]", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _truncate(text: str, limit: int) -> str:
    clean = sanitize_text_pii(text)
    if len(clean) <= limit:
        return clean
    return f"{clean[: limit - 1].rstrip()}…"


def _parse_iso_dt(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    s = raw.strip()
    if s.endswith("Z"):
        s = f"{s[:-1]}+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BRT_TZ)
    return dt


def _parse_decimal_str(raw: Any) -> Decimal | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        dec = Decimal(str(raw).strip())
        if not dec.is_finite() or dec <= Decimal("0"):
            return None
        return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def _read_bytes_nofollow(path: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> bytes:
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


def _validate_official_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return ""
    host = parsed.netloc.lower().split(":", 1)[0]
    if host in _ALLOWED_OFFICIAL_HOSTS or host.endswith(".gov.br"):
        if re.search(r"\s", url) or len(url) > 300:
            return ""
        return url.strip()
    return ""


def _resolve_codigo_ibge(raw_unidade: dict[str, Any], uf: str, mun: str) -> str | None:
    raw_ibge = raw_unidade.get("codigoIbge")
    if raw_ibge is not None and not isinstance(raw_ibge, bool):
        digits = re.sub(r"\D", "", str(raw_ibge))
        if len(digits) == 7:
            return digits
    if mun:
        matches = search_municipios(mun, uf=uf, limit=3)
        norm_mun = _normalize_text(mun)
        for item in matches:
            if _normalize_text(item.name) == norm_mun:
                return str(item.code_muni)
    return None


def classify_rural_notice(
    raw: dict[str, Any],
    now_utc: datetime,
    *,
    fallback_mod_code: int = 8,
    require_keyword_match: bool = True,
) -> dict[str, Any] | None:
    """Filtra, valida e anonimiza um edital PNCP de interesse rural (PNAE/PAA)."""
    sit = raw.get("situacaoCompraId")
    if sit is not None:
        try:
            if int(str(sit)) != 1:
                return None
        except ValueError:
            return None

    objeto_raw = str(raw.get("objetoCompra") or "").strip()
    norm_obj = _normalize_text(objeto_raw)
    if require_keyword_match and (
        not _RURAL_KEYWORDS_RE.search(norm_obj) or _EXCLUSION_KEYWORDS_RE.search(norm_obj)
    ):
        return None

    fim_dt = _parse_iso_dt(raw.get("dataEncerramentoProposta"))
    if fim_dt is None or fim_dt.astimezone(UTC) <= now_utc.astimezone(UTC):
        return None

    unidade = raw.get("unidadeOrgao")
    orgao_ent = raw.get("orgaoEntidade")
    if not isinstance(unidade, dict) or not isinstance(orgao_ent, dict):
        return None

    uf = str(unidade.get("ufSigla") or "").strip().upper()
    if uf not in VALID_UFS:
        return None

    mun = _truncate(str(unidade.get("municipioNome") or ""), 60)
    org = _truncate(
        str(orgao_ent.get("razaoSocial") or unidade.get("nomeUnidade") or ""),
        120,
    )
    if not org:
        return None

    controle = str(raw.get("numeroControlePNCP") or "").strip()
    cnpj_orgao = re.sub(r"\D", "", str(orgao_ent.get("cnpj") or ""))
    ano_raw = raw.get("anoCompra")
    seq_raw = raw.get("sequencialCompra")

    m_ctrl = _CONTROLE_PNCP_RE.match(controle)
    if (len(cnpj_orgao) != 14 or ano_raw is None or seq_raw is None) and m_ctrl:
        if len(cnpj_orgao) != 14:
            cnpj_orgao = m_ctrl.group(1)
        if seq_raw is None:
            seq_raw = m_ctrl.group(2)
        if ano_raw is None:
            ano_raw = m_ctrl.group(3)

    try:
        ano_int = int(str(ano_raw))
        seq_int = int(str(seq_raw))
    except (TypeError, ValueError):
        return None

    if len(cnpj_orgao) != 14 or seq_int <= 0 or ano_int < 2000:
        return None

    # URL oficial construída sem expor CNPJ do órgão como campo de dados estruturado.
    official_url = _validate_official_url(
        f"https://pncp.gov.br/app/editais/{cnpj_orgao}/{ano_int}/{seq_int}"
    )
    if not official_url:
        return None

    notice_id = f"{uf}-{ano_int}-{seq_int:06d}"

    mod_raw = raw.get("modalidadeId", fallback_mod_code)
    try:
        mod_code = int(str(mod_raw))
    except ValueError:
        mod_code = fallback_mod_code
    mod_slug, mod_label = _MODALITY_LABELS.get(mod_code, ("outro", "Contratação Pública"))

    val_dec = _parse_decimal_str(raw.get("valorTotalEstimado"))
    val_str = format(val_dec, "f") if val_dec is not None else None

    pub_raw = str(raw.get("dataPublicacaoPncp") or "")[:10]
    pub = pub_raw if re.match(r"^\d{4}-\d{2}-\d{2}$", pub_raw) else ""

    tags: list[str] = []
    if "pnae" in norm_obj or "merenda escolar" in norm_obj or "alimentacao escolar" in norm_obj:
        tags.append("pnae")
    if "paa" in norm_obj or "aquisicao de alimentos" in norm_obj:
        tags.append("paa")
    if "agricultura familiar" in norm_obj or "agricultor" in norm_obj:
        tags.append("agricultura_familiar")
    if "organico" in norm_obj or "agroecologic" in norm_obj:
        tags.append("organicos")
    if "chamada publica" in norm_obj:
        tags.append("chamada_publica")

    codigo_ibge = _resolve_codigo_ibge(unidade, uf, mun)

    return {
        "id": notice_id,
        "uf": uf,
        "codigo_ibge": codigo_ibge,
        "mun": mun,
        "org": org,
        "mod": mod_slug,
        "mod_label": mod_label,
        "obj": _truncate(objeto_raw, MAX_OBJ_LENGTH),
        "val": val_str,
        "fim": fim_dt.astimezone(BRT_TZ).isoformat(timespec="seconds"),
        "pub": pub,
        "url": official_url,
        "tags": tags,
    }


def _build_safe_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_NoRedirectHandler())


def fetch_pncp_page(
    *,
    data_final_yyyymmdd: str,
    modality_code: int,
    page: int,
    page_size: int = 50,
    timeout: float = 15.0,
    max_attempts: int = 2,
) -> dict[str, Any]:
    """Busca uma página da API pública do PNCP sem seguir redirects."""
    params = urllib.parse.urlencode(
        {
            "dataFinal": data_final_yyyymmdd,
            "codigoModalidadeContratacao": str(modality_code),
            "pagina": str(page),
            "tamanhoPagina": str(page_size),
        }
    )
    url = f"{PNCP_PROPOSTA_URL}?{params}"
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        method="GET",
    )
    opener = _build_safe_opener()

    attempts = max(1, max_attempts)
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                if status == 204:
                    return {"data": [], "paginasRestantes": 0}
                raw_bytes = resp.read(MAX_DOWNLOAD_BYTES + 1)
                if len(raw_bytes) > MAX_DOWNLOAD_BYTES:
                    raise RuntimeError("Resposta PNCP excedeu limite de tamanho seguro.")
                body = raw_bytes.decode("utf-8")
                if not body.strip():
                    return {"data": [], "paginasRestantes": 0}
                parsed = json.loads(body)
                return parsed if isinstance(parsed, dict) else {"data": [], "paginasRestantes": 0}
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 422):
                raise NonRetryablePncpError(
                    f"PNCP HTTP {exc.code} em modalidade={modality_code}"
                ) from exc
            last_exc = exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            last_exc = exc
        if attempt + 1 < attempts:
            time.sleep(min(2.0, 0.75 * (attempt + 1)))

    raise RuntimeError(f"Falha ao consultar PNCP após {attempts} tentativas: {last_exc}")


def collect_rural_notices(
    *,
    now_utc: datetime | None = None,
    days_ahead: int = 30,
    modalities: tuple[int, ...] = DEFAULT_MODALITIES,
    max_pages_per_modality: int = 8,
    max_per_uf: int = MAX_NOTICES_PER_UF,
    budget_seconds: float = 45.0,
    request_timeout: float = 12.0,
    page_fetcher: Any = None,
) -> tuple[dict[str, list[dict[str, Any]]], bool]:
    """Coleta editais rurais abertos no PNCP com deduplicação e limite por UF."""
    now_ref = now_utc or datetime.now(UTC)
    now_brt = now_ref.astimezone(BRT_TZ)
    data_final_str = (now_brt + timedelta(days=days_ahead)).strftime("%Y%m%d")
    fetcher = page_fetcher or fetch_pncp_page

    start = time.monotonic()
    seen_urls: set[str] = set()
    by_uf: dict[str, list[dict[str, Any]]] = {}
    any_page_ok = False

    for mod_code in modalities:
        consec_err = 0
        for page in range(1, max_pages_per_modality + 1):
            if (time.monotonic() - start) >= budget_seconds:
                break
            try:
                payload = fetcher(
                    data_final_yyyymmdd=data_final_str,
                    modality_code=mod_code,
                    page=page,
                    timeout=request_timeout,
                )
            except NonRetryablePncpError as exc:
                print(f"[pncp-rural] Parâmetro rejeitado mod={mod_code}: {exc}", file=sys.stderr)
                break
            except Exception as exc:
                consec_err += 1
                print(f"[pncp-rural] Erro mod={mod_code} p={page}: {exc}", file=sys.stderr)
                if consec_err >= 2:
                    break
                continue

            consec_err = 0
            any_page_ok = True
            items = payload.get("data")
            if not isinstance(items, list) or not items:
                break

            for raw_item in items:
                if not isinstance(raw_item, dict):
                    continue
                notice = classify_rural_notice(raw_item, now_ref, fallback_mod_code=mod_code)
                if notice is None:
                    continue
                url_key = str(notice["url"])
                if url_key in seen_urls:
                    continue
                seen_urls.add(url_key)
                by_uf.setdefault(str(notice["uf"]), []).append(notice)

            remaining_raw = payload.get("paginasRestantes")
            try:
                remaining = int(str(remaining_raw)) if remaining_raw is not None else 0
            except ValueError:
                remaining = 0
            if remaining <= 0 or bool(payload.get("empty")):
                break

    for uf, rows in list(by_uf.items()):
        rows.sort(key=lambda r: (str(r.get("fim") or ""), str(r.get("id") or "")))
        if len(rows) > max_per_uf:
            by_uf[uf] = rows[:max_per_uf]

    return by_uf, any_page_ok


def _gzip_deterministic(payload_bytes: bytes) -> bytes:
    return gzip.compress(payload_bytes, compresslevel=9, mtime=0)


def write_pncp_snapshot(
    web_out_dir: Path,
    pkg_manifest_path: Path | None,
    by_uf: dict[str, list[dict[str, Any]]],
    *,
    gerado_em: str,
    status: str,
) -> dict[str, Any]:
    """Grava shards ``pncp-UF.json.gz`` e manifesto com SHA-256."""
    web_out_dir.mkdir(parents=True, exist_ok=True)
    out_root = web_out_dir.resolve()
    for stale in web_out_dir.glob("pncp-*.json.gz"):
        uf_part = stale.name.removeprefix("pncp-").removesuffix(".json.gz")
        if uf_part in VALID_UFS and uf_part not in by_uf and not stale.is_symlink():
            stale.unlink()

    shards: dict[str, dict[str, Any]] = {}
    total_editais = 0
    for uf in sorted(by_uf):
        if uf not in VALID_UFS:
            raise ValueError(f"UF inválida rejeitada em write_pncp_snapshot: {uf!r}.")
        rows = by_uf[uf]
        if not rows:
            continue
        filename = f"pncp-{uf}.json.gz"
        target_path = web_out_dir / filename
        if target_path.is_symlink() or not target_path.resolve().is_relative_to(out_root):
            raise ValueError(f"Caminho de shard PNCP inválido/inseguro: '{target_path}'.")
        raw_obj = {
            "schema_version": PNCP_SCHEMA_VERSION,
            "uf": uf,
            "gerado_em": gerado_em,
            "fonte": PNCP_FONTE,
            "count": len(rows),
            "items": rows,
        }
        uncompressed = json.dumps(raw_obj, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        compressed = _gzip_deterministic(uncompressed)
        _write_bytes_nofollow(target_path, compressed)
        shards[uf] = {
            "uf": uf,
            "filename": filename,
            "sha256": hashlib.sha256(compressed).hexdigest().lower(),
            "size_bytes": len(compressed),
            "uncompressed_size_bytes": len(uncompressed),
            "count": len(rows),
        }
        total_editais += len(rows)

    manifest: dict[str, Any] = {
        "schema_version": PNCP_SCHEMA_VERSION,
        "status": status,
        "gerado_em": gerado_em,
        "fonte": PNCP_FONTE,
        "license": "Dados públicos governamentais (Lei nº 14.133/2021 — PNCP)",
        "total_editais": total_editais,
        "ufs_count": len(shards),
        "shards": shards,
        "notas": [
            "Snapshot estritamente institucional e anônimo: sem CPF/CNPJ de fornecedor, "
            "sem e-mail, sem telefone e sem nome de servidor público."
        ],
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _write_bytes_nofollow(web_out_dir / "pncp-manifest.json", manifest_bytes)
    if pkg_manifest_path is not None:
        _write_bytes_nofollow(pkg_manifest_path, manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Coleta snapshot Zero-PII de editais rurais abertos no PNCP (PNAE/PAA)."
    )
    parser.add_argument("--web-out-dir", type=Path, default=DEFAULT_WEB_OUT)
    parser.add_argument("--pkg-manifest", type=Path, default=DEFAULT_PKG_MANIFEST)
    parser.add_argument("--input-json", type=Path, default=None)
    parser.add_argument("--days-ahead", type=int, default=30)
    parser.add_argument("--max-pages", type=int, default=8)
    parser.add_argument("--budget-seconds", type=float, default=45.0)
    parser.add_argument("--timeout", type=float, default=12.0)
    parser.add_argument(
        "--no-network",
        action="store_true",
        help="Não consulta a rede; gera manifesto honesto aguardando_coleta.",
    )
    args = parser.parse_args(argv)

    now_utc = datetime.now(UTC)
    gerado_em = now_utc.astimezone(BRT_TZ).isoformat(timespec="seconds")

    if args.input_json is not None:
        raw_payload = json.loads(_read_bytes_nofollow(args.input_json).decode("utf-8"))
        items = (
            raw_payload.get("data", raw_payload) if isinstance(raw_payload, dict) else raw_payload
        )
        by_uf: dict[str, list[dict[str, Any]]] = {}
        seen_urls: set[str] = set()
        if isinstance(items, list):
            for row in items:
                if not isinstance(row, dict):
                    continue
                notice = classify_rural_notice(row, now_utc)
                if notice is None or notice["url"] in seen_urls:
                    continue
                seen_urls.add(str(notice["url"]))
                by_uf.setdefault(str(notice["uf"]), []).append(notice)
        status = "ok" if by_uf else "aguardando_coleta"
    elif args.no_network:
        by_uf = {}
        status = "aguardando_coleta"
    else:
        by_uf, any_page_ok = collect_rural_notices(
            now_utc=now_utc,
            days_ahead=args.days_ahead,
            max_pages_per_modality=args.max_pages,
            budget_seconds=args.budget_seconds,
            request_timeout=args.timeout,
        )
        status = "ok" if any_page_ok else "aguardando_coleta"

    manifest = write_pncp_snapshot(
        args.web_out_dir,
        args.pkg_manifest,
        by_uf,
        gerado_em=gerado_em,
        status=status,
    )
    print(
        f"OK [pncp-rural]: status={manifest['status']} total={manifest['total_editais']} "
        f"ufs={manifest['ufs_count']} gerado_em={manifest['gerado_em']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
