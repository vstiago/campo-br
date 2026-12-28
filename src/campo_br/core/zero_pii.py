"""Política estrita Zero-PII rural delegada a ``ecobr_core.zero_pii`` (``AGRO_PII_PACK``)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ecobr_core.zero_pii import (
    AGRO_PII_PACK,
    BASE_ZERO_PII_POLICY,
)
from ecobr_core.zero_pii import (
    assert_no_pii_in_mapping as _assert_no_pii_in_mapping,
)
from ecobr_core.zero_pii import (
    detect_pii_in_string as _detect_pii_in_string,
)

CAMPO_ZERO_PII_POLICY = AGRO_PII_PACK.merge(BASE_ZERO_PII_POLICY).extend(
    key_error_hint=AGRO_PII_PACK.key_error_hint
)
PROHIBITED_PII_KEYS: frozenset[str] = CAMPO_ZERO_PII_POLICY.prohibited_keys


def detect_pii_in_string(value: str) -> str | None:
    """Detecta padrões de PII pessoal, fundiária/rural ou coordenadas exatas de imóvel."""
    return _detect_pii_in_string(value, policy=CAMPO_ZERO_PII_POLICY)


def assert_no_pii_in_mapping(payload: Mapping[str, Any]) -> None:
    """Valida recursivamente que um mapeamento não contém chaves nem padrões de PII rural."""
    _assert_no_pii_in_mapping(payload, policy=CAMPO_ZERO_PII_POLICY)


__all__ = [
    "CAMPO_ZERO_PII_POLICY",
    "PROHIBITED_PII_KEYS",
    "assert_no_pii_in_mapping",
    "detect_pii_in_string",
]
