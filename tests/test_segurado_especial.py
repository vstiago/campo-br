"""Testes unitários e de borda do motor Segurado Especial (Lei nº 8.213/1991)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.catalog.municipios import get_municipio
from campo_br.models.segurado_especial import (
    CROSS_LINK_DIREITOS_BR_INSS,
    SeguradoEspecialInput,
)
from campo_br.rules.segurado_especial import avaliar_segurado_especial

IBGE_SORRISO_MT = "5107925"  # MF = 90 ha -> 4 MF = 360 ha
IBGE_QUIXADA_CE = "2311306"  # MF = 60 ha -> 4 MF = 240 ha


def _base_payload(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "codigo_ibge": IBGE_QUIXADA_CE,
        "area_total_ha": "100.00",
        "pessoas_dia_eventual_ano": 120,
        "possui_empregado_permanente": False,
        "dias_atividade_urbana_ano": 120,
        "possui_cnpj_ou_empresa": False,
        "outra_fonte_renda_descaracterizante": False,
        "sexo": "F",
        "idade_anos": 55,
        "anos_atividade_rural": 15,
        "possui_caf_ativa": True,
        "versao_normativa": "2027-01",
    }
    data.update(overrides)
    return data


def test_exact_4_mf_boundary_without_rounding() -> None:
    muni = get_municipio(IBGE_QUIXADA_CE)
    limite_exato = muni.mf_ha * Decimal("4")

    # Exatamente 4 MF: PERMITIDO
    res_ok = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(_base_payload(area_total_ha=str(limite_exato)))
    )
    assert res_ok.dentro_limite_4_mf is True
    assert res_ok.enquadrado is True
    assert res_ok.status_enquadramento == "enquadrado"
    assert res_ok.riscos_descaracterizacao == []
    assert res_ok.limite_4_mf_ha == limite_exato
    assert res_ok.cross_link_direitos_br == CROSS_LINK_DIREITOS_BR_INSS

    # +0.0001 ha acima de 4 MF: DESENQUADRADO mesmo que modulos_fiscais_exibicao arredonde p/ 4.0000
    acima_minimo = limite_exato + Decimal("0.0001")
    res_over = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(_base_payload(area_total_ha=str(acima_minimo)))
    )
    assert res_over.dentro_limite_4_mf is False
    assert res_over.enquadrado is False
    assert res_over.status_enquadramento == "desenquadrado"
    assert res_over.modulos_fiscais_exibicao == Decimal("4.0000")
    assert any("módulos fiscais" in r for r in res_over.riscos_descaracterizacao)


def test_pessoas_dia_and_dias_urbanos_boundaries() -> None:
    # 120 exato é permitido em ambos os limites
    res_120 = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(
            _base_payload(pessoas_dia_eventual_ano=120, dias_atividade_urbana_ano=120)
        )
    )
    assert res_120.enquadrado is True
    assert len(res_120.alertas) >= 3

    # 121 pessoas-dia descaracteriza
    res_121_p = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(_base_payload(pessoas_dia_eventual_ano=121))
    )
    assert res_121_p.enquadrado is False
    assert any("pessoas-dia" in r for r in res_121_p.riscos_descaracterizacao)

    # 121 dias urbanos descaracteriza
    res_121_u = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(_base_payload(dias_atividade_urbana_ano=121))
    )
    assert res_121_u.enquadrado is False
    assert any("urbana" in r for r in res_121_u.riscos_descaracterizacao)


def test_descaracterizantes_empregado_cnpj_e_outra_renda() -> None:
    res = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(
            _base_payload(
                possui_empregado_permanente=True,
                possui_cnpj_ou_empresa=True,
                outra_fonte_renda_descaracterizante=True,
                possui_caf_ativa=False,
            )
        )
    )
    assert res.enquadrado is False
    assert res.elegivel_aposentadoria_rural is False
    assert len(res.riscos_descaracterizacao) == 3
    assert any("permanente" in r for r in res.riscos_descaracterizacao)
    assert any(
        "§§ 8º e 9º" in r and "§ 14" in r and "MEI" in r for r in res.riscos_descaracterizacao
    )
    assert any("1,50%" in p for p in res.compatibilidade_politicas)
    assert len(res.checklist_provas) >= 5
    assert len(res.citacoes) == 3


def test_aposentadoria_rural_homem_mulher_e_carencia() -> None:
    # Mulher: 55 anos, 15 anos (180 meses) -> elegível
    res_f_ok = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(
            _base_payload(sexo="F", idade_anos=55, anos_atividade_rural=15)
        )
    )
    assert res_f_ok.idade_minima_aposentadoria == 55
    assert res_f_ok.meses_carencia_exigidos == 180
    assert res_f_ok.meses_carencia_estimados == 180
    assert res_f_ok.anos_faltantes_idade == 0
    assert res_f_ok.anos_faltantes_tempo == 0
    assert res_f_ok.elegivel_aposentadoria_rural is True

    # Homem: 59 anos, 14 anos -> faltam 1 ano idade e 1 ano tempo
    res_m_wait = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(
            _base_payload(sexo="M", idade_anos=59, anos_atividade_rural=14)
        )
    )
    assert res_m_wait.idade_minima_aposentadoria == 60
    assert res_m_wait.anos_faltantes_idade == 1
    assert res_m_wait.anos_faltantes_tempo == 1
    assert res_m_wait.elegivel_aposentadoria_rural is False

    # Homem: 60 anos, 15 anos -> elegível
    res_m_ok = avaliar_segurado_especial(
        SeguradoEspecialInput.model_validate(
            _base_payload(sexo="M", idade_anos=60, anos_atividade_rural=15)
        )
    )
    assert res_m_ok.elegivel_aposentadoria_rural is True


def test_zero_pii_and_strict_types() -> None:
    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(cpf="123.456.789-00"))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(numero_caf="CAF/MG/2024/0001234"))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(ctps="1234567"))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(possui_cnpj_ou_empresa="12345678000195"))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(possui_caf_ativa="CAF123"))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(area_total_ha=100.0))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(pessoas_dia_eventual_ano=True))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(dias_atividade_urbana_ano="120"))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(campo_extra=123))

    with pytest.raises(ValidationError):
        SeguradoEspecialInput.model_validate(_base_payload(codigo_ibge="12345"))

    with pytest.raises(KeyError):
        avaliar_segurado_especial(
            SeguradoEspecialInput.model_validate(_base_payload(codigo_ibge="9999999"))
        )
