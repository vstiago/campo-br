"""Testes unitários do motor de Energia Elétrica Rural & Irrigação (WBS 11.1)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.models.energia_irrigacao import (
    EnergiaIrrigacaoInput,
    GrupoTarifarioEnergia,
    RegiaoTarifariaEnergia,
)
from campo_br.rules.energia_irrigacao import calcular_energia_irrigacao


@pytest.mark.parametrize(
    ("regiao", "grupo", "desconto_esperado"),
    [
        ("nordeste_mg_poligono", "grupo_a", Decimal("90.00")),
        ("nordeste_mg_poligono", "grupo_b", Decimal("73.00")),
        ("norte_centro_oeste_mg_demais", "grupo_a", Decimal("80.00")),
        ("norte_centro_oeste_mg_demais", "grupo_b", Decimal("67.00")),
        ("demais_regioes", "grupo_a", Decimal("70.00")),
        ("demais_regioes", "grupo_b", Decimal("60.00")),
    ],
)
def test_matriz_descontos_ren_1000_art_186(
    regiao: RegiaoTarifariaEnergia,
    grupo: GrupoTarifarioEnergia,
    desconto_esperado: Decimal,
) -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "8.50",
            "dias_mes": 30,
            "tarifa_brl_kwh": "1.00",
            "regiao_tarifaria": regiao,
            "grupo_tarifario": grupo,
            "competencia": "2026-12",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.desconto_pct == desconto_esperado
    assert res.consumo_mensal_total_kwh == Decimal("2550.00")
    assert res.consumo_mensal_beneficio_kwh == Decimal("2550.00")
    assert res.consumo_mensal_fora_kwh == Decimal("0.00")
    assert res.custo_sem_beneficio_mensal_brl == Decimal("2550.00")
    econ = (Decimal("2550.00") * desconto_esperado / Decimal("100")).quantize(Decimal("0.01"))
    assert res.economia_mensal_brl == econ
    assert res.custo_com_beneficio_mensal_brl == Decimal("2550.00") - econ
    assert res.economia_anual_brl == econ * Decimal("12")


def test_conversao_cv_com_rendimento_e_tarifa_default() -> None:
    # 10 cv * 0.7355 = 7.3550 kW mecânica; / 0.85 = 8.652941... -> 8.6529 kW elétrica
    # 8.5 h * 30 dias * (7.355 / 0.85) = 2206.50 kWh exatos!
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "cv",
            "rendimento_motor_pct": "85.00",
            "horas_diarias_totais": "8.50",
            "regiao_tarifaria": "nordeste_mg_poligono",
            "grupo_tarifario": "grupo_b",
            "investimento_automacao_brl": "2577.20",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.potencia_mecanica_kw == Decimal("7.3550")
    assert res.potencia_eletrica_kw == Decimal("8.6529")
    assert res.usou_tarifa_referencia is True
    assert res.tarifa_brl_kwh == Decimal("0.8000")
    assert res.consumo_mensal_total_kwh == Decimal("2206.50")
    assert res.custo_sem_beneficio_mensal_brl == Decimal("1765.20")
    # 1765.20 * 0.73 = 1288.596 -> ROUND_HALF_UP = 1288.60
    assert res.economia_mensal_brl == Decimal("1288.60")
    assert res.custo_com_beneficio_mensal_brl == Decimal("476.60")
    assert res.economia_anual_brl == Decimal("15463.20")
    assert res.payback_simples_meses == Decimal("2.00")
    assert any("mediana ilustrativa" in a for a in res.alertas)


def test_teto_legal_8h30_e_alerta_horas_superiores() -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "10",
            "horas_diarias_beneficio": "12",
            "dias_mes": 30,
            "tarifa_brl_kwh": "1.00",
            "regiao_tarifaria": "demais_regioes",
            "grupo_tarifario": "grupo_b",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.teto_horas_excedido is True
    assert res.horas_diarias_beneficio_solicitadas == Decimal("12.00")
    assert res.horas_beneficio_aplicadas == Decimal("8.50")
    assert res.horas_fora_beneficio == Decimal("1.50")
    assert res.consumo_mensal_beneficio_kwh == Decimal("2550.00")
    assert res.consumo_mensal_fora_kwh == Decimal("450.00")
    assert any("8h30/dia" in a for a in res.alertas)
    assert any("superam o total de horas diárias" in a for a in res.alertas)


def test_tarifa_zero_e_payback_nao_aplicavel() -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "5",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "4",
            "tarifa_brl_kwh": "0",
            "investimento_automacao_brl": "1000.00",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.custo_sem_beneficio_mensal_brl == Decimal("0.00")
    assert res.economia_mensal_brl == Decimal("0.00")
    assert res.custo_com_beneficio_mensal_brl == Decimal("0.00")
    assert res.payback_simples_meses is None
    assert any("payback simples" in a for a in res.alertas)


def test_investimento_zero_e_horas_exatas_no_alerta() -> None:
    inp_zero = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "10",
            "horas_diarias_beneficio": "8.5001",
            "tarifa_brl_kwh": "1.00",
            "investimento_automacao_brl": "0",
        }
    )
    res_zero = calcular_energia_irrigacao(inp_zero)
    assert res_zero.investimento_automacao_brl == Decimal("0.00")
    assert res_zero.payback_simples_meses is None
    assert any("informado é zero (R$ 0,00)" in a for a in res_zero.alertas)
    assert any("8,5001 h/dia" in a and "8,50 h/dia" in a for a in res_zero.alertas)

    inp_sub = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "8",
            "tarifa_brl_kwh": "1.00",
            "investimento_automacao_brl": "0.004",
        }
    )
    res_sub = calcular_energia_irrigacao(inp_sub)
    assert res_sub.investimento_automacao_brl == Decimal("0.00")
    assert res_sub.payback_simples_meses is None
    assert any("informado é zero (R$ 0,00)" in a for a in res_sub.alertas)


def test_checklist_bess_dispensa_e_citacoes_2026() -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "20",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "8",
            "tarifa_brl_kwh": "0.75",
            "atividade": "aquicultura",
            "regiao_tarifaria": "norte_centro_oeste_mg_demais",
            "grupo_tarifario": "grupo_a",
            "classe_rural_ativa": True,
            "dispensa_licenca_ou_outorga": True,
            "medicao_separada_ou_programada": True,
            "inclui_carregamento_bateria_bess": True,
        }
    )
    res = calcular_energia_irrigacao(inp)
    by_code = {item.codigo: item for item in res.checklist_enquadramento}
    assert by_code["classe_rural"].status == "ok"
    assert by_code["licenciamento_agua"].status == "ok"
    assert "Dispensa legal" in by_code["licenciamento_agua"].detalhe
    assert by_code["medicao_horarios"].status == "ok"
    assert by_code["revisao_trienal"].status == "atencao"
    assert "visita técnica presencial" in by_code["revisao_trienal"].detalhe
    assert by_code["elegibilidade_carga_bess"].status == "bloqueante"
    assert any("1.162/2026" in a for a in res.alertas)

    normas = " ".join(c.norma for c in res.citacoes)
    for termo in (
        "1.000/2021",
        "15.235/2025",
        "1.147/2025",
        "137/2026",
        "10.438/2002",
        "7.891/2013",
    ):
        assert termo in normas
    assert "1.162/2026" in normas
    assert "B2 rural" in res.nota_extincao_b2_rural


def test_validacoes_estritas_e_sem_float() -> None:
    base: dict[str, Any] = {"potencia_valor": "10", "horas_diarias_totais": "8"}
    for bad in (
        {**base, "potencia_valor": 10.5},
        {**base, "potencia_valor": "0"},
        {**base, "rendimento_motor_pct": "0"},
        {**base, "horas_diarias_totais": "24.01"},
        {**base, "dias_mes": True},
        {**base, "dias_mes": 32},
        {**base, "classe_rural_ativa": "true"},
        {**base, "extra_field": "x"},
        {**base, "unidade_consumidora": "12345"},
        {**base, "numero_uc": "12345"},
        {**base, "codigo_instalacao": "99999"},
        {**base, "numero_medidor": "AB123"},
        {**base, "fatura_pdf": "conta.pdf"},
    ):
        with pytest.raises(ValidationError):
            EnergiaIrrigacaoInput.model_validate(bad)


def test_energia_irrigacao_aneel_precedencia_e_validacoes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gzip
    import hashlib
    import json

    from campo_br.catalog.aneel import ANEEL_DATA_FILENAME, ANEEL_MANIFEST_FILENAME

    # Rejeição de caracteres de controle (\n, \t, \r, \x00) e max_length=60
    for bad_dist in ("CEMIG\x00", "CEMIG\n", "COOP\t", "A\rB", "D" * 61):
        with pytest.raises(ValidationError):
            EnergiaIrrigacaoInput.model_validate(
                {
                    "potencia_valor": "10",
                    "horas_diarias_totais": "8",
                    "distribuidora_sigla": bad_dist,
                }
            )

    aneel_dir = tmp_path / "aneel"
    aneel_dir.mkdir()
    payload = {
        "dists": {
            "1": {
                "s": "CEMIG-D",
                "n": "CEMIG Distribuição",
                "t": "concessionaria",
                "reh": "REH 200/2026",
                "vi": "2026-05-28",
                "b2_tusd": "0.4123",
                "b2_te": "0.2891",
                "b2": "0.7014",
                "a4_fp": "0.4510",
            },
            "2": {
                "s": "COOP-A",
                "n": "Cooperativa Alpha",
                "t": "permissionaria",
                "vi": "2026-01-01",
                "b2_tusd": "0.3000",
                "b2_te": "0.2000",
                "b2": "0.5000",
            },
        },
        "muni": {"3106200": [1, 2]},
    }
    uncomp = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    comp = gzip.compress(uncomp, compresslevel=9, mtime=0)
    (aneel_dir / ANEEL_DATA_FILENAME).write_bytes(comp)
    (aneel_dir / ANEEL_MANIFEST_FILENAME).write_text(
        json.dumps(
            {
                "schema_version": "campo-br-aneel-v1",
                "status": "ok",
                "gerado_em": "2027-01-02T12:00:00-03:00",
                "data_referencia": "2027-01-02",
                "fonte": "ANEEL — Tarifas Homologadas e INDGER (Dados Abertos)",
                "license": "Dados Abertos ANEEL (Lei 12.527/2011)",
                "source_url": (
                    "https://dadosabertos.aneel.gov.br/dataset/"
                    "tarifas-distribuidoras-energia-eletrica"
                ),
                "filename": ANEEL_DATA_FILENAME,
                "sha256": hashlib.sha256(comp).hexdigest().lower(),
                "size_bytes": len(comp),
                "uncompressed_size_bytes": len(uncomp),
                "distribuidoras_count": 2,
                "municipios_count": 1,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )

    # 1. Precedência manual > ANEEL (mantém referencia_aneel anexada para transparência)
    res_manual = calcular_energia_irrigacao(
        EnergiaIrrigacaoInput(
            potencia_valor=Decimal("10"),
            horas_diarias_totais=Decimal("8"),
            tarifa_brl_kwh=Decimal("0.9500"),
            code_muni=3106200,
        ),
        aneel_local_dir=aneel_dir,
    )
    assert res_manual.tarifa_brl_kwh == Decimal("0.9500")
    assert res_manual.usou_tarifa_referencia is False
    assert res_manual.referencia_aneel is not None
    assert any("Tarifa manual informada prevaleceu" in a for a in res_manual.alertas)

    # 2. Grupo B usa B2 Rural ANEEL (0.7014)
    res_b2 = calcular_energia_irrigacao(
        EnergiaIrrigacaoInput(
            potencia_valor=Decimal("10"),
            horas_diarias_totais=Decimal("8"),
            grupo_tarifario="grupo_b",
            code_muni=3106200,
        ),
        aneel_local_dir=aneel_dir,
    )
    assert res_b2.tarifa_brl_kwh == Decimal("0.7014")
    assert res_b2.usou_tarifa_referencia is False
    assert any("CEMIG-D" in a and "B2 Rural Convencional" in a for a in res_b2.alertas)

    # 3. Grupo A usa A4 Verde Fora Ponta ANEEL (0.4510)
    res_a4 = calcular_energia_irrigacao(
        EnergiaIrrigacaoInput(
            potencia_valor=Decimal("10"),
            horas_diarias_totais=Decimal("8"),
            grupo_tarifario="grupo_a",
            code_muni=3106200,
        ),
        aneel_local_dir=aneel_dir,
    )
    assert res_a4.tarifa_brl_kwh == Decimal("0.4510")
    assert any("A4 Verde Fora Ponta" in a for a in res_a4.alertas)

    # 4. Grupo A sem A4 homologada (COOP-A) faz fallback para B2 Rural (0.5000)
    res_a4_fb = calcular_energia_irrigacao(
        EnergiaIrrigacaoInput(
            potencia_valor=Decimal("10"),
            horas_diarias_totais=Decimal("8"),
            grupo_tarifario="grupo_a",
            code_muni=3106200,
            distribuidora_sigla="COOP-A",
        ),
        aneel_local_dir=aneel_dir,
    )
    assert res_a4_fb.tarifa_brl_kwh == Decimal("0.5000")
    assert any("fallback B2 Rural" in a for a in res_a4_fb.alertas)

    # 5. Sem dado ANEEL (município ausente) cai no default TOML
    res_toml = calcular_energia_irrigacao(
        EnergiaIrrigacaoInput(
            potencia_valor=Decimal("10"),
            horas_diarias_totais=Decimal("8"),
            code_muni=3550308,
        ),
        aneel_local_dir=aneel_dir,
    )
    assert res_toml.usou_tarifa_referencia is True
    assert res_toml.referencia_aneel is None

    # 6. ValueError (symlink / SHA-256 inválido) propaga fail-closed
    bad_dir = tmp_path / "aneel_bad"
    bad_dir.mkdir()
    (bad_dir / ANEEL_MANIFEST_FILENAME).write_text(
        (aneel_dir / ANEEL_MANIFEST_FILENAME).read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bad_dir / ANEEL_DATA_FILENAME).symlink_to(aneel_dir / ANEEL_DATA_FILENAME)
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        calcular_energia_irrigacao(
            EnergiaIrrigacaoInput(
                potencia_valor=Decimal("10"),
                horas_diarias_totais=Decimal("8"),
                code_muni=3106200,
            ),
            aneel_local_dir=bad_dir,
        )

    # 7. FileNotFoundError faz fallback gracioso para TOML default
    def _raise_fnf(*_args: Any, **_kwargs: Any) -> Any:
        raise FileNotFoundError("ausente")

    monkeypatch.setattr("campo_br.rules.energia_irrigacao.get_aneel_municipio", _raise_fnf)
    res_fnf = calcular_energia_irrigacao(
        EnergiaIrrigacaoInput(
            potencia_valor=Decimal("10"),
            horas_diarias_totais=Decimal("8"),
            code_muni=3106200,
        ),
    )
    assert res_fnf.usou_tarifa_referencia is True
    assert res_fnf.referencia_aneel is None
