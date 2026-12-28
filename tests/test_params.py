"""Testes dos parâmetros normativos versionados em TOML e exportação params.json."""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

import pytest
from pydantic import ValidationError
from scripts.export_params_json import DEFAULT_OUTPUT, main, render_params_json

from campo_br.params import (
    CalendarioRuralParams,
    ContratosAgrariosParams,
    CreditoPresumidoGrupo,
    FunruralAliquota,
    IrpfRuralParams,
    ItrFaixaAliquota,
    ItrParams,
    PjRuralParams,
    PnaePaaParams,
    ReformaRuralParams,
    SalarioMinimoParams,
    SeguradoEspecialParams,
    StatutoryParams,
    TrabalhoRuralParams,
    list_param_versions,
    load_all_parameter_versions,
    load_params,
)

NORMATIVE_SECTIONS = (
    "salario_minimo",
    "funrural",
    "reforma_rural",
    "plano_safra",
    "proagro",
    "garantia_safra",
    "itr",
    "codigo_florestal",
    "irpf_rural",
    "calendario_rural",
    "segurado_especial",
    "trabalho_rural",
    "pnae_paa",
    "contratos_agrarios",
    "pj_rural",
)

OFFICIAL_ITR_MATRIX: tuple[tuple[str, str | None, str, str, str, str, str], ...] = (
    ("0.00", "50.00", "0.03", "0.20", "0.40", "0.70", "1.00"),
    ("50.00", "200.00", "0.07", "0.40", "0.80", "1.40", "2.00"),
    ("200.00", "500.00", "0.10", "0.60", "1.30", "2.30", "3.30"),
    ("500.00", "1000.00", "0.15", "0.85", "1.90", "3.30", "4.70"),
    ("1000.00", "5000.00", "0.30", "1.60", "3.40", "6.00", "8.60"),
    ("5000.00", None, "0.45", "3.00", "6.40", "12.00", "20.00"),
)


def test_toml_files_packaged_in_importlib_resources() -> None:
    entries = {
        entry.name for entry in files("campo_br.data").iterdir() if entry.name.endswith(".toml")
    }
    assert {"2026-12.toml", "2027-01.toml", "pgpm-pgpaf-2026-12.toml"}.issubset(entries)


def test_list_and_load_versions_by_name_and_date() -> None:
    metas = list_param_versions()
    assert [m.version for m in metas] == ["2026-12", "2027-01"]
    assert metas[0].effective_from == date(2026, 12, 1)
    assert metas[1].effective_from == date(2027, 1, 1)

    assert load_params("2026-12").meta.version == "2026-12"
    assert load_params("2027-01").meta.version == "2027-01"
    assert load_params(date(2026, 12, 25)).meta.version == "2026-12"
    assert load_params(date(2026, 12, 31)).meta.version == "2026-12"
    assert load_params(date(2027, 1, 1)).meta.version == "2027-01"
    assert load_params(date(2027, 1, 15)).meta.version == "2027-01"
    assert load_params("2026-12-25").meta.version == "2026-12"
    assert load_params("2027-01-15").meta.version == "2027-01"
    assert load_params(datetime(2027, 1, 15, 10, 30)).meta.version == "2027-01"
    # Data anterior à primeira versão recai na primeira tabela disponível.
    assert load_params(date(2025, 1, 1)).meta.version == "2026-12"

    with pytest.raises(ValueError, match="Versão ou data normativa inválida"):
        load_params("2099-99")


def test_salario_minimo_matches_ecobr_core_normativa() -> None:
    from ecobr_core.normativa import load_federal_normativa

    assert (
        load_params("2026-12").salario_minimo.valor
        == load_federal_normativa(date(2026, 12, 1)).salario_minimo.valor
    )
    assert (
        load_params("2027-01").salario_minimo.valor
        == load_federal_normativa("2027-01").salario_minimo.valor
    )


@pytest.mark.parametrize("version", ["2026-12", "2027-01"])
def test_all_sections_have_legal_basis_and_provisional_flag(version: str) -> None:
    params = load_params(version)
    for section_name in NORMATIVE_SECTIONS:
        section = getattr(params, section_name)
        assert isinstance(section.provisional, bool), f"{section_name}.provisional deve ser bool"
        assert isinstance(section.legal_basis, str) and section.legal_basis.strip()


def test_provisional_flags_per_version() -> None:
    p26 = load_params("2026-12")
    assert p26.meta.provisional is False
    for section_name in NORMATIVE_SECTIONS:
        assert getattr(p26, section_name).provisional is False
    for field in ("pf_jan_fev", "pf_mar_dez", "pj_jan_fev", "pj_mar_dez", "segurado_especial"):
        assert getattr(p26.funrural, field).provisional is False

    p27 = load_params("2027-01")
    assert p27.meta.provisional is True
    assert p27.salario_minimo.provisional is False
    assert "13.219" in p27.salario_minimo.legal_basis
    assert p27.funrural.provisional is True
    assert p27.funrural.pf_jan_fev.provisional is False
    assert p27.funrural.pf_mar_dez.provisional is True
    assert p27.funrural.pj_jan_fev.provisional is False
    assert p27.funrural.pj_mar_dez.provisional is True
    assert p27.funrural.segurado_especial.provisional is False
    assert p27.reforma_rural.provisional is True
    assert p27.garantia_safra.provisional is False
    assert "13.219" in p27.garantia_safra.legal_basis
    assert p27.plano_safra.provisional is False
    assert p27.proagro.provisional is False
    assert p27.itr.provisional is False
    assert p27.codigo_florestal.provisional is False
    assert p27.irpf_rural.provisional is True
    assert p27.pj_rural.provisional is True
    assert p27.calendario_rural.provisional is True
    assert p27.segurado_especial.provisional is False
    assert p27.trabalho_rural.provisional is False
    assert p27.pnae_paa.provisional is False


def _funrural_tuple(aliq: FunruralAliquota) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    return (aliq.prev, aliq.rat, aliq.senar, aliq.total)


def test_funrural_exact_sums_and_values() -> None:
    p26 = load_params("2026-12").funrural
    assert _funrural_tuple(p26.pf_jan_fev) == (
        Decimal("1.32"),
        Decimal("0.11"),
        Decimal("0.20"),
        Decimal("1.63"),
    )
    assert _funrural_tuple(p26.pj_jan_fev) == (
        Decimal("1.87"),
        Decimal("0.11"),
        Decimal("0.25"),
        Decimal("2.23"),
    )

    p27 = load_params("2027-01").funrural
    assert _funrural_tuple(p27.pf_jan_fev) == (
        Decimal("1.32"),
        Decimal("0.11"),
        Decimal("0.20"),
        Decimal("1.63"),
    )
    assert _funrural_tuple(p27.pf_mar_dez) == (
        Decimal("1.44"),
        Decimal("0.12"),
        Decimal("0.20"),
        Decimal("1.76"),
    )
    assert _funrural_tuple(p27.pj_jan_fev) == (
        Decimal("1.87"),
        Decimal("0.11"),
        Decimal("0.25"),
        Decimal("2.23"),
    )
    assert _funrural_tuple(p27.pj_mar_dez) == (
        Decimal("2.04"),
        Decimal("0.12"),
        Decimal("0.25"),
        Decimal("2.41"),
    )
    assert _funrural_tuple(p27.segurado_especial) == (
        Decimal("1.20"),
        Decimal("0.10"),
        Decimal("0.20"),
        Decimal("1.50"),
    )
    assert p27.folha_patronal_pct == Decimal("20.00")
    assert p27.rat_padrao_pct == Decimal("2.00")
    assert p27.fap_padrao == Decimal("1.00")
    assert p27.data_vigencia_lc239 == date(2027, 3, 1)
    assert p27.prazo_opcao_janeiro_2027 == date(2027, 2, 19)

    for version in load_all_parameter_versions():
        for field in ("pf_jan_fev", "pf_mar_dez", "pj_jan_fev", "pj_mar_dez", "segurado_especial"):
            aliq: FunruralAliquota = getattr(version.funrural, field)
            assert aliq.prev + aliq.rat + aliq.senar == aliq.total

    with pytest.raises(ValidationError, match="Soma FUNRURAL inconsistente"):
        FunruralAliquota(
            prev=Decimal("1.44"),
            rat=Decimal("0.12"),
            senar=Decimal("0.20"),
            total=Decimal("1.75"),
            provisional=True,
        )


@pytest.mark.parametrize("version", ["2026-12", "2027-01"])
def test_itr_6x5_matrix_matches_lei_9393_1996(version: str) -> None:
    itr = load_params(version).itr
    assert itr.pequena_gleba_amazonia_ocidental_pantanal_ha == Decimal("100.00")
    assert itr.pequena_gleba_amazonia_oriental_poligono_secas_ha == Decimal("50.00")
    assert itr.pequena_gleba_demais_regioes_ha == Decimal("30.00")
    assert itr.imposto_minimo == Decimal("10.00")
    assert len(itr.faixas_aliquota) == 6

    actual_matrix = tuple(
        (
            str(row.area_min_exclusiva_ha),
            str(row.area_max_ha) if row.area_max_ha is not None else None,
            str(row.gu_acima_80_pct),
            str(row.gu_acima_65_ate_80_pct),
            str(row.gu_acima_50_ate_65_pct),
            str(row.gu_acima_30_ate_50_pct),
            str(row.gu_ate_30_pct),
        )
        for row in itr.faixas_aliquota
    )
    assert actual_matrix == OFFICIAL_ITR_MATRIX


def test_itr_matrix_validation_rejects_discontinuity() -> None:
    bad_rows = [
        ItrFaixaAliquota(
            area_min_exclusiva_ha=Decimal("0.00"),
            area_max_ha=Decimal("50.00"),
            gu_acima_80_pct=Decimal("0.03"),
            gu_acima_65_ate_80_pct=Decimal("0.20"),
            gu_acima_50_ate_65_pct=Decimal("0.40"),
            gu_acima_30_ate_50_pct=Decimal("0.70"),
            gu_ate_30_pct=Decimal("1.00"),
        ),
        ItrFaixaAliquota(
            area_min_exclusiva_ha=Decimal("60.00"),
            area_max_ha=Decimal("200.00"),
            gu_acima_80_pct=Decimal("0.07"),
            gu_acima_65_ate_80_pct=Decimal("0.40"),
            gu_acima_50_ate_65_pct=Decimal("0.80"),
            gu_acima_30_ate_50_pct=Decimal("1.40"),
            gu_ate_30_pct=Decimal("2.00"),
        ),
        ItrFaixaAliquota(
            area_min_exclusiva_ha=Decimal("200.00"),
            area_max_ha=Decimal("500.00"),
            gu_acima_80_pct=Decimal("0.10"),
            gu_acima_65_ate_80_pct=Decimal("0.60"),
            gu_acima_50_ate_65_pct=Decimal("1.30"),
            gu_acima_30_ate_50_pct=Decimal("2.30"),
            gu_ate_30_pct=Decimal("3.30"),
        ),
        ItrFaixaAliquota(
            area_min_exclusiva_ha=Decimal("500.00"),
            area_max_ha=Decimal("1000.00"),
            gu_acima_80_pct=Decimal("0.15"),
            gu_acima_65_ate_80_pct=Decimal("0.85"),
            gu_acima_50_ate_65_pct=Decimal("1.90"),
            gu_acima_30_ate_50_pct=Decimal("3.30"),
            gu_ate_30_pct=Decimal("4.70"),
        ),
        ItrFaixaAliquota(
            area_min_exclusiva_ha=Decimal("1000.00"),
            area_max_ha=Decimal("5000.00"),
            gu_acima_80_pct=Decimal("0.30"),
            gu_acima_65_ate_80_pct=Decimal("1.60"),
            gu_acima_50_ate_65_pct=Decimal("3.40"),
            gu_acima_30_ate_50_pct=Decimal("6.00"),
            gu_ate_30_pct=Decimal("8.60"),
        ),
        ItrFaixaAliquota(
            area_min_exclusiva_ha=Decimal("5000.00"),
            area_max_ha=None,
            gu_acima_80_pct=Decimal("0.45"),
            gu_acima_65_ate_80_pct=Decimal("3.00"),
            gu_acima_50_ate_65_pct=Decimal("6.40"),
            gu_acima_30_ate_50_pct=Decimal("12.00"),
            gu_ate_30_pct=Decimal("20.00"),
        ),
    ]
    with pytest.raises(ValidationError, match="Descontinuidade"):
        ItrParams(
            pequena_gleba_amazonia_ocidental_pantanal_ha=Decimal("100.00"),
            pequena_gleba_amazonia_oriental_poligono_secas_ha=Decimal("50.00"),
            pequena_gleba_demais_regioes_ha=Decimal("30.00"),
            imposto_minimo=Decimal("10.00"),
            faixas_aliquota=bad_rows,
            provisional=False,
            legal_basis="Lei nº 9.393/1996",
        )


def test_ecosystem_consistency_and_domain_values() -> None:
    p26 = load_params("2026-12")
    p27 = load_params("2027-01")

    # Salário mínimo (consistente com mei-br e direitos-br)
    assert p26.salario_minimo.valor == Decimal("1621.00")
    assert p27.salario_minimo.valor == Decimal("1743.00")

    # Reforma tributária
    assert p27.reforma_rural.limite_nao_contribuinte_anual == Decimal("3600000.00")
    assert p27.reforma_rural.dispensa_cnpj_ate == date(2028, 12, 31)
    assert p27.reforma_rural.cbs_referencia_pct == Decimal("10.50")
    assert p27.reforma_rural.cbs_efetiva_pct == Decimal("10.40")
    assert p27.reforma_rural.ibs_teste_pct == Decimal("0.10")
    assert p27.reforma_rural.redutor_agro_alimentos_pct == Decimal("60.00")
    assert p27.reforma_rural.inicio_cobranca_efetiva == date(2027, 3, 1)
    assert p27.reforma_rural.credito_presumido_c_default_pct == Decimal("0.00")
    assert p26.reforma_rural.credito_presumido_grupos == ()
    assert p26.reforma_rural.inicio_cobranca_efetiva == date(2027, 1, 1)

    grupos = {g.codigo: g for g in p27.reforma_rural.credito_presumido_grupos}
    assert set(grupos) == {"grupo_1", "grupo_2", "grupo_3", "grupo_4", "integrado", "geral"}
    assert (grupos["grupo_1"].cbs_pct, grupos["grupo_1"].ibs_pct, grupos["grupo_1"].total_pct) == (
        Decimal("2.32"),
        Decimal("0.022"),
        Decimal("2.342"),
    )
    assert (grupos["grupo_2"].cbs_pct, grupos["grupo_2"].ibs_pct, grupos["grupo_2"].total_pct) == (
        Decimal("2.59"),
        Decimal("0.025"),
        Decimal("2.615"),
    )
    assert (grupos["grupo_3"].cbs_pct, grupos["grupo_3"].ibs_pct, grupos["grupo_3"].total_pct) == (
        Decimal("4.36"),
        Decimal("0.040"),
        Decimal("4.400"),
    )
    assert (grupos["grupo_4"].cbs_pct, grupos["grupo_4"].ibs_pct, grupos["grupo_4"].total_pct) == (
        Decimal("4.08"),
        Decimal("0.038"),
        Decimal("4.118"),
    )
    assert (
        grupos["integrado"].cbs_pct,
        grupos["integrado"].ibs_pct,
        grupos["integrado"].total_pct,
    ) == (
        Decimal("1.58"),
        Decimal("0.015"),
        Decimal("1.595"),
    )
    assert (grupos["geral"].cbs_pct, grupos["geral"].ibs_pct, grupos["geral"].total_pct) == (
        Decimal("3.12"),
        Decimal("0.029"),
        Decimal("3.149"),
    )
    with pytest.raises(ValidationError, match="inconsistente"):
        CreditoPresumidoGrupo(
            codigo="bad",
            nome="Grupo inválido",
            cbs_pct=Decimal("2.32"),
            ibs_pct=Decimal("0.022"),
            total_pct=Decimal("2.350"),
            exemplos="Teste",
        )
    dup_grupo = p27.reforma_rural.credito_presumido_grupos[0]
    with pytest.raises(ValidationError, match="únicos"):
        ReformaRuralParams.model_validate(
            {
                **p27.reforma_rural.model_dump(),
                "credito_presumido_grupos": (dup_grupo, dup_grupo),
            }
        )

    # Plano Safra 2026/2027 (consistente com direitos-br)
    ps = p27.plano_safra
    assert ps.safra == "2026/2027"
    assert ps.pronaf_limite_renda_bruta_anual == Decimal("500000.00")
    assert ps.pronaf_b_limite_renda_bruta_anual == Decimal("60000.00")
    assert ps.pronaf_max_modulos_fiscais == Decimal("4.0")
    assert ps.pronaf_min_pct_renda_rural == Decimal("50.0")
    assert ps.pronamp_limite_renda_bruta_anual == Decimal("3500000.00")
    assert ps.pronamp_min_pct_renda_rural == Decimal("80.0")
    assert "7º" not in p26.itr.legal_basis
    assert "7º" not in p27.itr.legal_basis
    assert "11" in p26.itr.legal_basis
    assert "11" in p27.itr.legal_basis
    assert ps.desconto_car_regular_pp == Decimal("0.50")
    assert ps.desconto_praticas_sustentaveis_pp == Decimal("0.50")

    by_code = {linha.codigo: linha for linha in ps.linhas}
    assert len(by_code) == 13
    expected_rates = {
        "pronaf_grupo_b": Decimal("0.50"),
        "pronaf_agroecologia": Decimal("1.00"),
        "pronaf_alimentos_basicos": Decimal("2.00"),
        "pronaf_jovem": Decimal("2.00"),
        "pronaf_maquinas_pequenas": Decimal("1.50"),
        "pronaf_milho_cafe_frutas_leite": Decimal("5.50"),
        "pronaf_soja_corte_geral": Decimal("7.50"),
        "pronamp_geral": Decimal("9.00"),
        "emp_pca_12k": Decimal("8.00"),
        "emp_renovagro_ambiental": Decimal("8.50"),
        "emp_renovagro_pca": Decimal("9.50"),
        "emp_inovagro_proirriga_moderfrota_pronamp": Decimal("11.50"),
        "emp_custeio_moderfrota": Decimal("12.50"),
    }
    for code, rate in expected_rates.items():
        assert by_code[code].juros_anual_pct == rate
    assert by_code["pronaf_jovem"].teto_operacao == Decimal("50000.00")

    # Garantia-Safra
    gs = p27.garantia_safra
    assert gs.gatilho_perda_pct == Decimal("40.00")
    assert gs.beneficio_valor == Decimal("1200.00")
    assert gs.contribuicao_agricultor == Decimal("24.00")
    assert gs.contribuicao_municipio == Decimal("72.00")
    assert gs.contribuicao_estado == Decimal("144.00")
    assert gs.contribuicao_uniao_min == Decimal("480.00")
    assert gs.max_modulos_fiscais == Decimal("4.0")
    assert gs.estados_habilitados == [
        "AL",
        "AM",
        "BA",
        "CE",
        "MA",
        "MG",
        "PB",
        "PE",
        "PI",
        "RN",
        "SE",
    ]
    assert gs.culturas_cobertas == ["feijão", "milho", "arroz", "mandioca", "algodão"]

    # Código Florestal
    cf = p27.codigo_florestal
    assert cf.rl_amazonia_floresta_pct == Decimal("80.00")
    assert cf.rl_amazonia_cerrado_pct == Decimal("35.00")
    assert cf.rl_demais_regioes_pct == Decimal("20.00")
    assert cf.art67_max_modulos_fiscais == Decimal("4.0")
    assert cf.marco_temporal_consolidacao == date(2008, 7, 22)


def test_strict_decimal_and_immutability() -> None:
    with pytest.raises(ValidationError, match="float"):
        SalarioMinimoParams(valor=1743.0, provisional=True, legal_basis="Teste")  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="booleano"):
        SalarioMinimoParams(valor=True, provisional=True, legal_basis="Teste")  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="String decimal inválida"):
        SalarioMinimoParams(valor="1743,00", provisional=True, legal_basis="Teste")  # type: ignore[arg-type]

    with pytest.raises(ValidationError, match="extra"):
        StatutoryParams.model_validate({"extra_field": "nope"})

    params = load_params("2027-01")
    with pytest.raises(ValidationError):
        params.salario_minimo.valor = Decimal("1.00")

    bad_reforma = params.reforma_rural.model_dump()
    bad_reforma["credito_presumido_c_default_pct"] = Decimal("100.01")
    with pytest.raises(ValidationError):
        ReformaRuralParams.model_validate(bad_reforma)

    # Validações de irpf_rural e calendario_rural
    bad_irpf = params.irpf_rural.model_dump()
    bad_irpf["tabela_progressiva_anual"][1]["base_min_exclusiva"] = Decimal("30000.00")
    with pytest.raises(ValidationError, match="Descontinuidade"):
        IrpfRuralParams.model_validate(bad_irpf)

    bad_irpf_rate = params.irpf_rural.model_dump()
    bad_irpf_rate["tabela_progressiva_anual"][2]["aliquota_pct"] = Decimal("5.00")
    with pytest.raises(ValidationError, match="monotonicamente"):
        IrpfRuralParams.model_validate(bad_irpf_rate)

    bad_cal = params.calendario_rural.model_dump()
    bad_cal["ditr_inicio_mes"] = 10
    bad_cal["ditr_fim_mes"] = 9
    with pytest.raises(ValidationError, match="ditr_inicio_mes"):
        CalendarioRuralParams.model_validate(bad_cal)

    bad_cal_bool = params.calendario_rural.model_dump()
    bad_cal_bool["ditr_inicio_mes"] = True
    with pytest.raises(ValidationError):
        CalendarioRuralParams.model_validate(bad_cal_bool)

    bad_cal_date = params.calendario_rural.model_dump()
    bad_cal_date["inicio_plano_safra_mes"] = 2
    bad_cal_date["inicio_plano_safra_dia"] = 30
    with pytest.raises(ValidationError, match="Combinacao invalida"):
        CalendarioRuralParams.model_validate(bad_cal_date)

    # Validações de segurado_especial e trabalho_rural
    bad_se = params.segurado_especial.model_dump()
    bad_se["max_pessoas_dia_ano"] = True
    with pytest.raises(ValidationError):
        SeguradoEspecialParams.model_validate(bad_se)

    bad_se_mf = params.segurado_especial.model_dump()
    bad_se_mf["max_modulos_fiscais"] = Decimal("0")
    with pytest.raises(ValidationError):
        SeguradoEspecialParams.model_validate(bad_se_mf)

    bad_tr = params.trabalho_rural.model_dump()
    bad_tr["lavoura_inicio_hora"] = 24
    with pytest.raises(ValidationError):
        TrabalhoRuralParams.model_validate(bad_tr)

    bad_tr_win = params.trabalho_rural.model_dump()
    bad_tr_win["pecuaria_inicio_hora"] = 4
    bad_tr_win["pecuaria_fim_hora"] = 4
    with pytest.raises(ValidationError, match="pecuaria_inicio_hora"):
        TrabalhoRuralParams.model_validate(bad_tr_win)

    bad_tr_desc = params.trabalho_rural.model_dump()
    bad_tr_desc["desconto_max_moradia_pct"] = Decimal("100.01")
    with pytest.raises(ValidationError):
        TrabalhoRuralParams.model_validate(bad_tr_desc)

    assert params.pnae_paa.pnae_cota_minima_pct == Decimal("45.00")
    assert params.pnae_paa.pnae_cota_historica_pct == Decimal("30.00")
    assert params.pnae_paa.pnae_teto_individual_anual == Decimal("40000.00")
    assert params.pnae_paa.pnae_acrescimo_organicos_max_pct == Decimal("30.00")
    assert params.pnae_paa.paa_teto_cds_individual_anual == Decimal("15000.00")
    assert "15.226/2025" in params.pnae_paa.legal_basis

    bad_pnae = params.pnae_paa.model_dump()
    bad_pnae["pnae_cota_minima_pct"] = Decimal("25.00")
    with pytest.raises(ValidationError, match="pnae_cota_minima_pct"):
        PnaePaaParams.model_validate(bad_pnae)

    ca = params.contratos_agrarios
    assert ca.teto_parceria_terra_nua_pct == Decimal("20.00")
    assert ca.teto_parceria_pecuaria_ultra_extensiva_pct == Decimal("75.00")
    assert ca.teto_arrendamento_geral_pct == Decimal("15.00")
    assert ca.teto_arrendamento_parcial_intensivo_pct == Decimal("30.00")
    assert ca.antecedencia_notificacao_meses == 6
    assert ca.lembrete_antecipado_notificacao_dias == 30
    bad_ca = ca.model_dump()
    bad_ca["teto_parceria_terra_preparada_pct"] = Decimal("15.00")
    with pytest.raises(ValidationError, match="estritamente crescentes"):
        ContratosAgrariosParams.model_validate(bad_ca)

    pjp = params.pj_rural
    assert pjp.presuncao_irpj_base_pct == Decimal("8.00")
    assert pjp.presuncao_csll_base_pct == Decimal("12.00")
    assert pjp.lc224_limite_receita_anual == Decimal("5000000.00")
    assert pjp.lc224_fator_majoracao_excedente == Decimal("1.10")
    assert pjp.dividendo_isencao_mensal_brl == Decimal("50000.00")
    assert pjp.dividendo_irrf_aliquota_pct == Decimal("10.00")
    assert pjp.inss_teto_brl == Decimal("8475.55")
    assert pjp.substitui_pis_cofins_por_cbs_ibs is (params.meta.version == "2027-01")
    bad_pjp = pjp.model_dump()
    bad_pjp["irpfm_limite_anual_brl"] = Decimal("500000.00")
    with pytest.raises(ValidationError, match="irpfm_limite_anual_brl"):
        PjRuralParams.model_validate(bad_pjp)

    rc = params.renegociacao_credito
    assert rc.taxa_inadimplencia_default_anual_pct == Decimal("12.00")
    assert rc.multa_atraso_default_pct == Decimal("2.00")
    assert rc.nota_extraordinaria_prazo_contratacao == date(2027, 4, 16)
    assert "15.577/2026" in rc.nota_extraordinaria_lei
    assert "5.360/2026" in rc.nota_extraordinaria_resolucao
    assert rc.proagro_resolucao == "Resolução CMN nº 5.315/2026"
    assert rc.provisional is False

    rg = params.romaneio_graos
    assert rg.saca_kg == Decimal("60.00")
    assert rg.quebra_tecnica_padrao_mensal_pct == Decimal("0.30")
    assert rg.tolerancia_conferencia_kg == Decimal("1.00")
    assert {c.codigo for c in rg.culturas} == {"soja", "milho", "arroz", "feijao", "trigo"}
    soja = next(c for c in rg.culturas if c.codigo == "soja")
    assert soja.umidade_base_pct == Decimal("14.00")
    assert soja.impureza_base_pct == Decimal("1.00")
    assert soja.avariados_base_pct == Decimal("8.00")
    assert soja.provisional is False
    milho = next(c for c in rg.culturas if c.codigo == "milho")
    assert milho.umidade_base_pct == Decimal("14.00")
    assert milho.avariados_base_pct == Decimal("6.00")
    arroz = next(c for c in rg.culturas if c.codigo == "arroz")
    assert arroz.provisional is True

    pec = params.pecuaria
    assert pec.ua_referencia_kg == Decimal("450.00")
    assert pec.arroba_kg == Decimal("15.00")
    assert pec.dias_mes_leite == 30
    assert pec.fator_itr_grande_porte == Decimal("1.00")
    assert pec.fator_itr_medio_porte == Decimal("0.25")
    assert pec.limiar_dispensa_amazonia_ocidental_pantanal_ha == Decimal("1000.00")
    assert pec.limiar_dispensa_amazonia_oriental_semiarido_ha == Decimal("500.00")
    assert pec.limiar_dispensa_demais_ha == Decimal("200.00")
    assert pec.provisional is True
    assert len(pec.categorias) == 8
    assert {z.codigo for z in pec.zonas_pecuaria} == {"zp1", "zp2", "zp3", "zp4", "zp5"}
    assert all(z.provisional is True for z in pec.zonas_pecuaria)

    cu = params.campo_util
    assert cu.calagem_divisor_prnt == Decimal("10.00")
    assert cu.calibracao_fator_constante == Decimal("600.00")
    assert cu.semeadura_fator_gramas_ha == Decimal("10000.00")
    assert cu.al_mg_fator_default == Decimal("2.00")
    assert cu.ca_mg_minimo_default == Decimal("2.00")
    assert cu.area_fatores_ha.alqueire_paulista == Decimal("2.42")
    assert cu.area_fatores_ha.alqueire_mineiro_goiano == Decimal("4.84")
    assert cu.area_fatores_ha.alqueire_baiano == Decimal("9.68")
    assert cu.area_fatores_ha.alqueire_norte == Decimal("2.7225")
    assert cu.area_fatores_ha.tarefa_baiana == Decimal("0.4356")
    assert cu.area_fatores_ha.tarefa_sergipana == Decimal("0.3025")
    assert cu.area_fatores_ha.tarefa_cearense == Decimal("0.363")
    assert cu.area_fatores_ha.quadra_sesmaria_rs == Decimal("87.12")
    assert cu.massa_fatores_kg.arroba == Decimal("15.00")
    assert cu.massa_fatores_kg.saca_60kg == Decimal("60.00")
    assert cu.massa_fatores_kg.tonelada == Decimal("1000.00")
    assert cu.provisional is True

    ei = params.energia_irrigacao
    assert ei.cv_para_kw == Decimal("0.7355")
    assert ei.limite_diario_beneficio_horas == Decimal("8.50")
    assert ei.revisao_cadastral_anos == 3
    assert ei.aviso_previo_revisao_meses == 6
    assert ei.max_periodos_flexiveis_mme137 == 3
    assert ei.tarifa_referencia_default_brl_kwh == Decimal("0.80")
    assert ei.descontos.nordeste_mg_poligono.grupo_a_pct == Decimal("90.00")
    assert ei.descontos.nordeste_mg_poligono.grupo_b_pct == Decimal("73.00")
    assert ei.descontos.norte_centro_oeste_mg_demais.grupo_a_pct == Decimal("80.00")
    assert ei.descontos.norte_centro_oeste_mg_demais.grupo_b_pct == Decimal("67.00")
    assert ei.descontos.demais_regioes.grupo_a_pct == Decimal("70.00")
    assert ei.descontos.demais_regioes.grupo_b_pct == Decimal("60.00")
    assert ei.provisional is False

    dt = params.delta_t_clima
    assert dt.delta_t_ideal_min_c == Decimal("2.00")
    assert dt.delta_t_ideal_max_c == Decimal("8.00")
    assert dt.delta_t_atencao_max_c == Decimal("10.00")
    assert dt.vento_ideal_min_kmh == Decimal("3.00")
    assert dt.vento_ideal_max_kmh == Decimal("10.00")
    assert dt.vento_atencao_max_kmh == Decimal("15.00")
    assert dt.chuva_limiar_evitar_mm_h == Decimal("0.10")
    assert dt.horizonte_horas_padrao == 72
    assert dt.cache_ttl_segundos == 1800
    assert dt.stull_temp_min_c == Decimal("-20.00")
    assert dt.stull_temp_max_c == Decimal("50.00")
    assert dt.stull_rh_min_pct == Decimal("5.00")
    assert dt.stull_rh_max_pct == Decimal("99.00")
    assert dt.provisional is True


def _assert_no_floats(node: object) -> None:
    assert not isinstance(node, float), f"JSON não deve conter float: {node!r}"
    if isinstance(node, dict):
        for value in node.values():
            _assert_no_floats(value)
    elif isinstance(node, list):
        for item in node:
            _assert_no_floats(item)


def test_exported_params_json_is_deterministic_and_float_free(tmp_path: Path) -> None:
    assert DEFAULT_OUTPUT.is_file(), "web/data/params.json deve estar commitado"
    expected = render_params_json()
    actual = DEFAULT_OUTPUT.read_text(encoding="utf-8")
    assert actual == expected
    assert actual.endswith("\n")
    assert main(["--check"]) == 0

    parsed = json.loads(actual)
    _assert_no_floats(parsed)
    assert [v["meta"]["version"] for v in parsed["versions"]] == ["2026-12", "2027-01"]
    assert parsed["versions"][1]["salario_minimo"]["valor"] == "1743.00"
    assert parsed["versions"][1]["funrural"]["pf_mar_dez"]["total"] == "1.76"
    assert len(parsed["pgpm_pgpaf"]["pgpaf"]) == 62
    assert len(parsed["pgpm_pgpaf"]["pgpm"]) == 39
    # Verifica ordenação de chaves canônica
    assert actual == json.dumps(parsed, ensure_ascii=False, indent=2, sort_keys=True) + "\n"

    # Testa --check falhando quando arquivo está desatualizado
    stale = tmp_path / "params.json"
    stale.write_text("{}\n", encoding="utf-8")
    assert main(["--output", str(stale), "--check"]) == 1
