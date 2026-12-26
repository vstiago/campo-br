"""Testes unitários e de conformidade normativa para o Simulador PGPAF & Comparador PGPM."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.models.pgpm_pgpaf import PgpmPgpafInput
from campo_br.params import load_pgpm_pgpaf_params
from campo_br.rules.pgpm_pgpaf import (
    listar_produtos_pgpaf,
    listar_produtos_pgpm,
    simular_pgpm_pgpaf,
)


def test_pgpaf_regras_toml_e_helpers() -> None:
    cat = load_pgpm_pgpaf_params()
    assert cat.pgpaf_regras is not None
    assert cat.pgpaf_regras.teto_anual_custeio == Decimal("5000.00")
    assert cat.pgpaf_regras.teto_anual_investimento == Decimal("2000.00")
    assert cat.pgpaf_regras.investimento_corte_produto_principal_pct == Decimal("35.00")
    assert cat.pgpaf_regras.cesta_peso_produto_pct == Decimal("25.00")
    assert cat.pgpaf_regras.linhas_excluidas == ["agroindustria", "floresta", "cotas_partes"]
    assert cat.pgpaf_meta.vigencia_inicio == date(2026, 12, 10)
    assert cat.pgpaf_meta.vigencia_fim == date(2027, 1, 9)

    pgpaf_map = listar_produtos_pgpaf()
    pgpm_map = listar_produtos_pgpm()
    assert "BANANA" in pgpaf_map and "CE" in pgpaf_map["BANANA"]
    assert "Soja" in pgpm_map and len(pgpm_map["Soja"]) == 27


def test_pgpaf_custeio_feliz_e_ordem_abatimento() -> None:
    # BANANA/CE na Portaria 380/2026: garantia=32.45, mercado=17.00, bonus=47.61%
    res = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "CE",
                "modalidade": "custeio",
                "produto_pgpaf": "banana",
                "valor_parcela_brl": "10000.00",
                "reducao_proagro_mais_brl": "2500.00",
                "reducao_bonus_adimplencia_brl": "500.00",
                "preco_recebido_pgpaf_brl": "18.00",
            }
        )
    )
    p = res.pgpaf
    assert p.elegivel is True
    assert p.bonus_pct_tabela == Decimal("47.61")
    assert p.bonus_pct_aplicado == Decimal("47.61")
    assert p.base_calculo_apos_abatimentos_brl == Decimal("7000.00")
    # 7000.00 * 47.61 / 100 = 3332.70 (abaixo do teto de R$ 5.000,00)
    assert p.bonus_bruto_calculado_brl == Decimal("3332.70")
    assert p.bonus_estimado_brl == Decimal("3332.70")
    assert p.limitado_pelo_teto is False
    assert p.parcela_liquida_estimada_brl == Decimal("3667.30")
    assert p.preco_garantia_brl == Decimal("32.45")
    assert p.preco_mercado_brl == Decimal("17.00")
    assert p.diferenca_preco_garantia_brl == Decimal("-14.45")
    assert p.diferenca_preco_mercado_brl == Decimal("1.00")
    assert "90 dias" in p.antecipacao_dias_nota


def test_pgpaf_reducoes_previas_zeram_base() -> None:
    res = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "PE",
                "modalidade": "custeio",
                "produto_pgpaf": "BANANA",
                "valor_parcela_brl": "2000.00",
                "reducao_proagro_mais_brl": "1500.00",
                "reducao_bonus_adimplencia_brl": "800.00",
            }
        )
    )
    assert res.pgpaf.base_calculo_apos_abatimentos_brl == Decimal("0.00")
    assert res.pgpaf.bonus_estimado_brl == Decimal("0.00")
    assert res.pgpaf.parcela_liquida_estimada_brl == Decimal("0.00")
    assert any("superaram o valor da parcela" in a for a in res.alertas)


def test_pgpaf_tetos_parcial_e_total_custeio_e_investimento() -> None:
    # Custeio: teto R$ 5.000,00; já usado R$ 3.500,00 -> remanescente R$ 1.500,00
    res_c = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "SE",
                "modalidade": "custeio",
                "produto_pgpaf": "LARANJA",  # 76.60%
                "valor_parcela_brl": "10000.00",
                "bonus_ja_utilizado_ano_brl": "3500.00",
            }
        )
    )
    assert res_c.pgpaf.bonus_bruto_calculado_brl == Decimal("7660.00")
    assert res_c.pgpaf.teto_anual_remanescente_brl == Decimal("1500.00")
    assert res_c.pgpaf.bonus_estimado_brl == Decimal("1500.00")
    assert res_c.pgpaf.limitado_pelo_teto is True

    # Custeio com teto totalmente esgotado
    res_esgot = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "SE",
                "modalidade": "custeio",
                "produto_pgpaf": "LARANJA",
                "valor_parcela_brl": "5000.00",
                "bonus_ja_utilizado_ano_brl": "5500.00",
            }
        )
    )
    assert res_esgot.pgpaf.teto_anual_remanescente_brl == Decimal("0.00")
    assert res_esgot.pgpaf.bonus_estimado_brl == Decimal("0.00")
    assert res_esgot.pgpaf.limitado_pelo_teto is True

    # Investimento com produto >= 35% -> usa bônus do produto limitado a R$ 2.000,00
    res_inv = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "SP",
                "modalidade": "investimento",
                "produto_pgpaf": "MANGA",  # 71.18%
                "valor_parcela_brl": "5000.00",
                "participacao_produto_renda_pct": "35.00",
            }
        )
    )
    assert res_inv.pgpaf.criterio_calculo == "produto_principal"
    assert res_inv.pgpaf.bonus_pct_aplicado == Decimal("71.18")
    assert res_inv.pgpaf.bonus_bruto_calculado_brl == Decimal("3559.00")
    assert res_inv.pgpaf.teto_anual_brl == Decimal("2000.00")
    assert res_inv.pgpaf.bonus_estimado_brl == Decimal("2000.00")
    assert res_inv.pgpaf.limitado_pelo_teto is True
    assert "30 dias" in res_inv.pgpaf.antecipacao_dias_nota


@pytest.mark.parametrize(
    ("uf", "expected_pct"),
    [
        ("AL", Decimal("6.78")),
        ("BA", Decimal("3.10")),
        ("ES", Decimal("9.92")),
        ("RJ", Decimal("2.37")),
        ("RN", Decimal("0.67")),
        ("SP", Decimal("0.00")),
    ],
)
def test_pgpaf_investimento_cesta_oficial_por_uf(uf: str, expected_pct: Decimal) -> None:
    res = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": uf,
                "modalidade": "investimento",
                "produto_pgpaf": "BANANA",
                "participacao_produto_renda_pct": "34.99",
                "valor_parcela_brl": "10000.00",
            }
        )
    )
    assert res.pgpaf.criterio_calculo == "cesta_oficial"
    assert res.pgpaf.bonus_pct_tabela == expected_pct
    assert len(res.pgpaf.cesta_componentes) == 4
    # RN comprova exclusão explícita do FEIJÃO CAUPI na cesta oficial
    if uf == "RN":
        assert res.pgpaf.cesta_regra_nota is not None
        assert "CAUPI" in res.pgpaf.cesta_regra_nota


@pytest.mark.parametrize(
    ("override", "keyword"),
    [
        ({"possui_caf_ativo": False}, "MCR 10-15-14"),
        ({"pagamento_ate_vencimento": False}, "vencimento"),
        ({"pessoa_fisica": False}, "jurídica"),
        ({"linha_pronaf": "agroindustria"}, "agroindustria"),
        ({"linha_pronaf": "floresta"}, "floresta"),
        ({"linha_pronaf": "cotas_partes"}, "cotas_partes"),
        (
            {"modalidade": "investimento", "atividade_nao_agropecuaria": True},
            "não agropecuária",
        ),
    ],
)
def test_pgpaf_todas_vedacoes(override: dict[str, object], keyword: str) -> None:
    payload: dict[str, object] = {
        "uf": "BA",
        "modalidade": "custeio",
        "produto_pgpaf": "MANGA",
        "valor_parcela_brl": "5000.00",
        **override,
    }
    res = simular_pgpm_pgpaf(PgpmPgpafInput.model_validate(payload))
    assert res.pgpaf.elegivel is False
    assert res.pgpaf.bonus_pct_aplicado == Decimal("0.00")
    assert res.pgpaf.bonus_estimado_brl == Decimal("0.00")
    assert res.pgpaf.limitado_pelo_teto is False
    assert any(keyword.lower() in m.lower() for m in res.pgpaf.motivos_inelegibilidade)


def test_pgpaf_produto_ausente_na_portaria_uf() -> None:
    res = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "SP",
                "modalidade": "custeio",
                "produto_pgpaf": "BANANA",
                "valor_parcela_brl": "5000.00",
            }
        )
    )
    assert res.pgpaf.produto_encontrado_na_portaria is False
    assert res.pgpaf.bonus_pct_tabela == Decimal("0.00")
    assert res.pgpaf.bonus_estimado_brl == Decimal("0.00")
    assert any("não consta" in a for a in res.alertas)


def test_pgpm_abaixo_igual_acima_e_oeste_ba() -> None:
    # Soja Brasil: minimo = 76.34
    abaixo = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "MT",
                "produto_pgpaf": "FEIJÃO CAUPI",
                "produto_pgpm": "soja",
                "preco_recebido_pgpm_brl": "70.00",
                "quantidade_unidades_pgpm": "100",
            }
        )
    )
    assert abaixo.pgpm is not None
    assert abaixo.pgpm.situacao == "abaixo"
    assert abaixo.pgpm.abaixo_do_minimo is True
    assert abaixo.pgpm.diferenca_unitaria_brl == Decimal("-6.34")
    assert abaixo.pgpm.diferenca_pct == Decimal("-8.30")
    assert abaixo.pgpm.valor_total_diferenca_brl == Decimal("-634.00")
    assert len(abaixo.pgpm.instrumentos_conab) == 4

    igual = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "MT",
                "produto_pgpaf": "FEIJÃO CAUPI",
                "produto_pgpm": "Soja",
                "preco_recebido_pgpm_brl": "76.34",
            }
        )
    )
    assert igual.pgpm is not None
    assert igual.pgpm.situacao == "igual"
    assert igual.pgpm.abaixo_do_minimo is False
    assert igual.pgpm.instrumentos_conab == []

    # Exceção parcial Oeste da Bahia no Milho (49.98 vs 66.24 no restante da BA)
    ba_oeste = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "BA",
                "produto_pgpaf": "MILHO",
                "produto_pgpm": "Milho",
                "preco_recebido_pgpm_brl": "55.00",
                "oeste_ba": True,
            }
        )
    )
    assert ba_oeste.pgpm is not None
    assert ba_oeste.pgpm.preco_minimo_brl == Decimal("49.98")
    assert ba_oeste.pgpm.situacao == "acima"

    ba_geral = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "BA",
                "produto_pgpaf": "MILHO",
                "produto_pgpm": "Milho",
                "preco_recebido_pgpm_brl": "55.00",
                "oeste_ba": False,
            }
        )
    )
    assert ba_geral.pgpm is not None
    assert ba_geral.pgpm.preco_minimo_brl == Decimal("66.24")
    assert ba_geral.pgpm.situacao == "abaixo"


def test_pgpaf_rejeita_float_e_zero_pii() -> None:
    with pytest.raises(ValidationError):
        PgpmPgpafInput.model_validate({"uf": "BA", "valor_parcela_brl": 100.5})
    with pytest.raises(ValidationError):
        PgpmPgpafInput.model_validate({"uf": "BA", "possui_caf_ativo": "CAF/BA/2026/001"})
    with pytest.raises(ValidationError):
        PgpmPgpafInput.model_validate({"uf": "BA", "contrato": "123456"})


def test_pgpaf_cesta_todas_27_ufs_e_alertas() -> None:
    esperado = {
        "AL": Decimal("6.78"),
        "BA": Decimal("3.10"),
        "ES": Decimal("9.92"),
        "RJ": Decimal("2.37"),
        "RN": Decimal("0.67"),
    }
    todas_ufs = (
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
    )
    for uf in todas_ufs:
        res = simular_pgpm_pgpaf(
            PgpmPgpafInput.model_validate(
                {
                    "uf": uf,
                    "modalidade": "investimento",
                    "usar_cesta_investimento": True,
                    "valor_parcela_brl": "5000.00",
                }
            )
        )
        exp = esperado.get(uf, Decimal("0.00"))
        assert res.pgpaf.bonus_pct_tabela == exp, uf
        if uf in esperado:
            assert res.pgpaf.produto_encontrado_na_portaria is True
        else:
            assert res.pgpaf.produto_encontrado_na_portaria is False
            assert any("cesta oficial não consta" in a for a in res.alertas)

    # Cesta selecionada explicitamente em modalidade custeio
    res_custeio_cesta = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "BA",
                "modalidade": "custeio",
                "produto_pgpaf": "Cesta de produtos",
                "valor_parcela_brl": "5000.00",
            }
        )
    )
    assert res_custeio_cesta.pgpaf.criterio_calculo == "cesta_oficial"
    assert any("destina-se às operações de investimento" in a for a in res_custeio_cesta.alertas)

    # Produto vazio em custeio não cita usar_cesta_investimento
    with pytest.raises(ValueError, match="modalidade custeio") as exc_info:
        simular_pgpm_pgpaf(
            PgpmPgpafInput.model_validate(
                {"uf": "BA", "modalidade": "custeio", "valor_parcela_brl": "5000.00"}
            )
        )
    assert "usar_cesta_investimento" not in str(exc_info.value)


def test_pgpaf_empate_round_half_up_0405() -> None:
    # 25.00 * 1.62 / 100 = 0.405 -> ROUND_HALF_UP -> 0.41
    # ALHO/BA tem bonus_pct = 1.62% na Portaria SAF/MDA nº 380/2026
    res = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "BA",
                "modalidade": "custeio",
                "produto_pgpaf": "ALHO",
                "valor_parcela_brl": "25.00",
            }
        )
    )
    assert res.pgpaf.bonus_pct_tabela == Decimal("1.62")
    assert res.pgpaf.bonus_bruto_calculado_brl == Decimal("0.41")
    assert res.pgpaf.bonus_estimado_brl == Decimal("0.41")
