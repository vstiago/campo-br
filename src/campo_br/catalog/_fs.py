"""Helpers compartilhados de I/O seguro (``O_NOFOLLOW``) e HTTP HTTPS ``.gov.br`` sem redirects.

Mantém implementação 100% stdlib para preservar o wheel enxuto (``click``, ``mcp``,
``pydantic``). Reutilizado pelos loaders de ``campo_br.catalog`` e pelos scripts ETL.
"""

from __future__ import annotations

import ipaddress
import os
import re
import stat
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_CONTROL_OR_WS_RE = re.compile(r"[\s\x00-\x1f\x7f]")
_DEFAULT_READ_CHUNK_BYTES = 65536
_DEFAULT_MAX_URL_LENGTH = 2048
_DEFAULT_NON_RETRYABLE_STATUSES: frozenset[int] = frozenset({400, 401, 403, 404, 405, 422})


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


def build_no_redirect_opener() -> urllib.request.OpenerDirector:
    """Cria um opener ``urllib`` que recusa qualquer redirecionamento 3xx."""
    return urllib.request.build_opener(_NoRedirectHandler())


def assert_safe_https_gov_url(
    url: str,
    *,
    allowed_hosts: tuple[str, ...] = (),
    allow_gov_br: bool = True,
    max_length: int = _DEFAULT_MAX_URL_LENGTH,
) -> str:
    """Valida URL HTTPS estrita em domínio ``.gov.br`` (ou allowlist) sem credenciais."""
    cleaned = url.strip()
    if not cleaned or len(cleaned) > max_length or _CONTROL_OR_WS_RE.search(cleaned):
        raise ValueError(f"URL inválida ou insegura: {url!r}.")
    if "\\" in cleaned:
        raise ValueError(f"Barra invertida não permitida na URL: {url!r}.")
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError(f"URL deve usar https:// com host explícito: {url!r}.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"Credenciais embutidas não são permitidas na URL: {url!r}.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Porta inválida na URL: {url!r}.") from exc
    if port is not None and port != 443:
        raise ValueError(f"Porta não permitida na URL (apenas 443): {url!r}.")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError(f"Host ausente na URL: {url!r}.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError(f"Endereço IP literal não permitido na URL: {host!r}.")

    normalized_allowed = tuple(h.lower().rstrip(".") for h in allowed_hosts)
    is_gov = allow_gov_br and (host == "gov.br" or host.endswith(".gov.br"))
    is_listed = host in normalized_allowed
    if not (is_gov or is_listed):
        raise ValueError(f"Host fora da allowlist oficial (.gov.br): {host!r}.")
    return cleaned


def read_regular_file_nofollow(path: Path, max_bytes: int) -> bytes:
    """Lê arquivo regular sem seguir symlinks (``O_NOFOLLOW``) com limite estrito de bytes."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"Acesso seguro recusado para '{path}': {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Arquivo '{path}' não é um arquivo regular.")
        if st.st_size > max_bytes:
            raise ValueError(
                f"Arquivo '{path}' excede o limite seguro ({st.st_size} > {max_bytes} bytes)."
            )
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, _DEFAULT_READ_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Leitura de '{path}' excedeu limite de {max_bytes} bytes.")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def read_bytes_nofollow(path: Path, max_bytes: int) -> bytes:
    """Lê bytes recusando symlinks explicitamente (mensagem uniforme nos ETLs)."""
    if path.is_symlink():
        raise ValueError(f"Symlink recusado por segurança: '{path}'.")
    return read_regular_file_nofollow(path, max_bytes)


def read_prefix_nofollow(path: Path, max_bytes: int) -> bytes:
    """Lê apenas os primeiros ``max_bytes`` de um arquivo regular sem seguir symlinks."""
    if path.is_symlink():
        raise ValueError(f"Symlink recusado por segurança: '{path}'.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"Acesso seguro recusado para '{path}': {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Arquivo '{path}' não é um arquivo regular.")
        return os.read(fd, max_bytes)
    finally:
        os.close(fd)


def write_bytes_nofollow(path: Path, data: bytes) -> None:
    """Grava bytes em arquivo regular recusando symlinks (``O_NOFOLLOW`` + ``S_ISREG``)."""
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


def safe_write_in_dir(base_dir: Path, filename: str, data: bytes) -> Path:
    """Garante que ``filename`` permaneça dentro de ``base_dir`` e grava via ``O_NOFOLLOW``."""
    base_dir.mkdir(parents=True, exist_ok=True)
    root = base_dir.resolve()
    target = base_dir / filename
    if not target.resolve().is_relative_to(root):
        raise ValueError(f"Caminho fora do diretório permitido: '{target}'.")
    write_bytes_nofollow(target, data)
    return target


def http_get_bytes_with_backoff(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    max_bytes: int = 50 * 1024 * 1024,
    max_attempts: int = 2,
    backoff_seconds: float = 1.0,
    allowed_hosts: tuple[str, ...] = (),
    allow_gov_br: bool = True,
    non_retryable_statuses: frozenset[int] = _DEFAULT_NON_RETRYABLE_STATUSES,
) -> tuple[int, bytes]:
    """Executa GET HTTPS ``.gov.br`` sem redirects, com streaming limitado e backoff curto."""
    safe_url = assert_safe_https_gov_url(
        url,
        allowed_hosts=allowed_hosts,
        allow_gov_br=allow_gov_br,
    )
    req = urllib.request.Request(safe_url, headers=headers or {}, method="GET")
    opener = build_no_redirect_opener()
    attempts = max(1, max_attempts)
    last_exc: Exception | None = None

    for attempt in range(attempts):
        try:
            with opener.open(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200))
                if status == 204:
                    return 204, b""
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = resp.read(_DEFAULT_READ_CHUNK_BYTES)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise RuntimeError(
                            f"Resposta de {safe_url} excedeu limite seguro ({max_bytes} bytes)."
                        )
                    chunks.append(chunk)
                return status, b"".join(chunks)
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if 300 <= exc.code < 400 or exc.code in non_retryable_statuses:
                raise
            if attempt + 1 >= attempts:
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt + 1 >= attempts:
                raise
        time.sleep(min(backoff_seconds * (2**attempt), 30.0))

    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"Falha inesperada ao consultar {safe_url}.")


def stream_https_to_file_nofollow(
    url: str,
    dest: Path,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
    max_bytes: int = 300 * 1024 * 1024,
    allowed_hosts: tuple[str, ...] = (),
    allow_gov_br: bool = True,
) -> int:
    """Baixa HTTPS ``.gov.br`` em streaming para arquivo temporário e promove via ``os.replace``."""
    safe_url = assert_safe_https_gov_url(
        url,
        allowed_hosts=allowed_hosts,
        allow_gov_br=allow_gov_br,
    )
    if dest.is_symlink():
        raise ValueError(f"Symlink recusado para escrita por segurança: '{dest}'.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(safe_url, headers=headers or {}, method="GET")
    opener = build_no_redirect_opener()
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    tmp_path = Path(tmp_name)

    total = 0
    fd_closed = False
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Arquivo temporário não é regular: '{tmp_path}'.")
        with opener.open(req, timeout=timeout) as resp:
            while True:
                chunk = resp.read(_DEFAULT_READ_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise RuntimeError(
                        f"Download de {safe_url} excedeu limite seguro ({max_bytes} bytes)."
                    )
                view = memoryview(chunk)
                written = 0
                while written < len(view):
                    written += os.write(fd, view[written:])
        os.close(fd)
        fd_closed = True
        if dest.is_symlink():
            raise ValueError(f"Symlink recusado para escrita por segurança: '{dest}'.")
        os.replace(tmp_path, dest)
    except Exception:
        if not fd_closed:
            os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    return total


__all__ = [
    "_NoRedirectHandler",
    "assert_safe_https_gov_url",
    "build_no_redirect_opener",
    "http_get_bytes_with_backoff",
    "read_bytes_nofollow",
    "read_prefix_nofollow",
    "read_regular_file_nofollow",
    "safe_write_in_dir",
    "stream_https_to_file_nofollow",
    "write_bytes_nofollow",
]
