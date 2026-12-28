"""Modelos estruturados de citações legais delegados a ``ecobr_core.citations``."""

from __future__ import annotations

from ecobr_core.citations import (
    ActionStep,
    LegalCitation,
    StatutoryDeadline,
    validate_https_url,
)

_validate_https_url = validate_https_url

AVISO_LEGAL_CAMPO = (
    "Resultado informativo e educacional baseado exclusivamente na legislação federal vigente, "
    "nos dados públicos oficiais compilados e nos parâmetros anônimos informados. "
    "Não substitui orientação de engenheiro agrônomo (nem Receita Agronômica ou laudo PROAGRO), "
    "contador rural, assistência técnica e extensão rural (EMATER/ATER) ou análise de instituição "
    "financeira. Em emergências climáticas ou desastres, acione a Defesa Civil (199), "
    "Bombeiros (193) ou SAMU (192)."
)

__all__ = [
    "AVISO_LEGAL_CAMPO",
    "ActionStep",
    "LegalCitation",
    "StatutoryDeadline",
    "_validate_https_url",
    "validate_https_url",
]
