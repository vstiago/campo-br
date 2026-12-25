"""Testes do aviso legal rural e modelos estruturados de citações, prazos e etapas."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from campo_br.core.citations import (
    AVISO_LEGAL_CAMPO,
    ActionStep,
    LegalCitation,
    StatutoryDeadline,
)


def test_aviso_legal_campo_covers_required_disclaimers() -> None:
    text = AVISO_LEGAL_CAMPO.lower()
    assert "engenheiro agrônomo" in text
    assert "receita agronômica" in text
    assert "laudo proagro" in text
    assert "contador rural" in text
    assert "emater/ater" in text
    assert "instituição financeira" in text
    assert "199" in text
    assert "193" in text
    assert "192" in text


def test_legal_citation_defaults_frozen_and_strict() -> None:
    cit = LegalCitation(
        norma="LC nº 214/2025",
        dispositivo="arts. 164 a 168",
        url_oficial="https://www.planalto.gov.br/",
        resumo="Regras aplicáveis ao produtor rural.",
    )
    assert cit.provisional is False

    prov = LegalCitation(norma="LC nº 239/2026", dispositivo="art. 1º", provisional=True)
    assert prov.provisional is True

    with pytest.raises(ValidationError):
        cit.norma = "Outra"

    with pytest.raises(ValidationError):
        LegalCitation(norma="Lei X", dispositivo="art. 1º", extra_field="nope")  # type: ignore[call-arg]

    with pytest.raises(ValidationError):
        LegalCitation(norma="", dispositivo="art. 1º")


def test_statutory_deadline_validation() -> None:
    deadline = StatutoryDeadline(
        descricao="Prazo de opção irretratável FUNRURAL 2027",
        prazo_quantidade=0,
        unidade="dias_corridos",
        data_limite=date(2027, 2, 19),
        base_legal="IN RFB nº 2.321/2026",
        provisional=True,
    )
    assert deadline.data_limite == date(2027, 2, 19)
    assert deadline.provisional is True

    with pytest.raises(ValidationError):
        StatutoryDeadline(
            descricao="Prazo inválido",
            prazo_quantidade=-1,
            unidade="meses",
            base_legal="Lei X",
        )


def test_action_step_validation() -> None:
    step = ActionStep(
        ordem=1,
        canal="EMATER/ATER",
        acao="Conferir enquadramento da unidade familiar.",
        documentos_sugeridos=["Documentos pessoais exigidos pelo canal oficial"],
        url_oficial="https://www.gov.br/mda/",
    )
    assert step.ordem == 1
    assert len(step.documentos_sugeridos) == 1

    with pytest.raises(ValidationError):
        ActionStep(ordem=0, canal="Banco", acao="Solicitar análise.")

    with pytest.raises(ValidationError):
        step.canal = "Outro"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://www.planalto.gov.br/",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "//evil.example/path",
        "   ",
        "not-a-url",
    ],
)
def test_url_oficial_rejects_non_https(bad_url: str) -> None:
    with pytest.raises(ValidationError, match="url_oficial"):
        LegalCitation(norma="Lei X", dispositivo="art. 1º", url_oficial=bad_url)

    with pytest.raises(ValidationError, match="url_oficial"):
        ActionStep(ordem=1, canal="EMATER/ATER", acao="Consultar.", url_oficial=bad_url)
