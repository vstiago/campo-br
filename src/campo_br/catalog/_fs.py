"""Shim de I/O seguro (``O_NOFOLLOW``) e HTTPS ``.gov.br`` delegado a ``ecobr_core.snapshots``."""

from __future__ import annotations

from pathlib import Path

from ecobr_core.snapshots import (
    _NoRedirectHandler,
    assert_safe_https_gov_url,
    build_no_redirect_opener,
    download_https_to_file,
    http_get_bytes,
    read_prefix_nofollow,
    safe_write_in_dir,
    write_bytes_nofollow,
)
from ecobr_core.snapshots import (
    read_regular_file_nofollow as _core_read_regular_file_nofollow,
)

_DEFAULT_NON_RETRYABLE_STATUSES: frozenset[int] = frozenset({400, 401, 403, 404, 405, 422})
_HTTP_LIMIT_EXCEEDED_PREFIX = "Resposta HTTP excedeu limite"
_DOWNLOAD_LIMIT_EXCEEDED_PREFIX = "Download excedeu limite"


def read_regular_file_nofollow(path: Path, max_bytes: int) -> bytes:
    """Lê arquivo regular via ``ecobr_core.snapshots`` preservando mensagem ``Acesso seguro``."""
    try:
        return _core_read_regular_file_nofollow(path, max_bytes)
    except ValueError as exc:
        if "Symlink recusado" in str(exc):
            raise ValueError(f"Acesso seguro recusado para '{path}': {exc}") from exc
        raise


def read_bytes_nofollow(path: Path, max_bytes: int) -> bytes:
    """Lê bytes recusando symlinks explicitamente (mensagem uniforme nos ETLs)."""
    if path.is_symlink():
        raise ValueError(f"Symlink recusado por segurança: '{path}'.")
    return read_regular_file_nofollow(path, max_bytes)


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
    """Executa GET HTTPS ``.gov.br`` sem redirects via ``ecobr_core.snapshots.http_get_bytes``."""
    try:
        return http_get_bytes(
            url,
            headers=headers,
            timeout=timeout,
            max_bytes=max_bytes,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
            allowed_hosts=allowed_hosts,
            allow_gov_br=allow_gov_br,
            redirect_policy="no_redirect",
            non_retryable_statuses=non_retryable_statuses,
        )
    except ValueError as exc:
        if str(exc).startswith(_HTTP_LIMIT_EXCEEDED_PREFIX):
            raise RuntimeError(str(exc)) from exc
        raise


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
    """Baixa HTTPS ``.gov.br`` atomicamente via ``ecobr_core.snapshots.download_https_to_file``."""
    try:
        total, _ = download_https_to_file(
            url,
            dest,
            headers=headers,
            timeout=timeout,
            max_bytes=max_bytes,
            allowed_hosts=allowed_hosts,
            allow_gov_br=allow_gov_br,
            redirect_policy="no_redirect",
        )
    except ValueError as exc:
        if str(exc).startswith(_DOWNLOAD_LIMIT_EXCEEDED_PREFIX):
            raise RuntimeError(str(exc)) from exc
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
