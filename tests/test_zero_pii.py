"""Testes rigorosos da política Zero-PII rural e modelos Pydantic v2 estritos."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.core.zero_pii import (
    PROHIBITED_PII_KEYS,
    assert_no_pii_in_mapping,
    detect_pii_in_string,
)
from campo_br.models import StrictInputModel, StrictOutputModel, UfBrasil


class _SampleInput(StrictInputModel):
    codigo_ibge: str
    uf: UfBrasil
    area_ha: Decimal
    observacao: str | None = None
    centroid_lat: str | None = None
    centroid_lon: str | None = None


class _SampleOutput(StrictOutputModel):
    resumo: str
    valor: Decimal


@pytest.mark.parametrize(
    ("sample", "expected_fragment"),
    [
        ("123.456.789-01", "CPF"),
        ("123 456 789 01", "CPF"),
        ("12345678901", "11 dígitos"),
        ("12.345.678/0001-95", "CNPJ"),
        ("12.ABC.345/01DE-35", "CNPJ"),
        ("AB.CDE.FGH/0001-12", "CNPJ"),
        ("12345678000195", "14 dígitos"),
        ("12ABC345000195", "CNPJ alfanumérico"),
        ("ABCDEFGH000112", "CNPJ alfanumérico"),
        ("CNPJ: 12ABC34501DE35", "CNPJ alfanumérico"),
        ("123.45678.90-1", "NIS"),
        ("MT-5107909-1A2B3C4D5E6F78901234567890ABCDEF", "CAR"),
        ("mt-5107909-1a2b3c4d5e6f78901234567890abcdef", "CAR"),
        ("SP-3550308-1A2B.3C4D.5E6F.7890.1234.5678.90AB.CDEF", "CAR"),
        ("PR-4106902-1a2b 3c4d 5e6f 7890 1234 5678 90ab cdef", "CAR"),
        ("123.456.789.012-3", "CCIR"),
        ("123456789012-3", "CCIR"),
        ("1234567890123", "13 dígitos"),
        ("CCIR: 9876543210123", "CCIR"),
        ("CCIR nº 123456", "CCIR"),
        ("1.234.567-8", "NIRF/CIB"),
        ("NIRF: 1.234.567-8", "NIRF/CIB"),
        ("NIRF/CIB: 1.234.567-8", "NIRF/CIB"),
        ("CIB 1234567-8", "NIRF/CIB"),
        ("CIB nº 1234567-8", "NIRF/CIB"),
        ("NIRF 123456", "NIRF/CIB"),
        ("CIB 9876543", "NIRF/CIB"),
        ("CAF/MG/2024/0001234", "CAF/DAP"),
        ("DAP nº 202400123456", "CAF/DAP"),
        ("SDW123456789012", "CAF/DAP"),
        ("Matrícula nº 45.678", "matrícula"),
        ("matricula: 12345", "matrícula"),
        ("Matrícula nº 2026", "matrícula"),
        ("35260112345678000195550010000001231000001234", "44 dígitos"),
        ("3526 0112 3456 7800 0195 5500 1000 0001 2310 0000 1234", "44 dígitos"),
        ("01310-100", "CEP"),
        ("+55 (65) 99999-1234", "telefone"),
        ("(11) 3456-7890", "telefone"),
        ("550e8400-e29b-41d4-a716-446655440000", "Pix"),
        ("produtor@exemplo.rural.br", "e-mail"),
        ("-12.3456, -55.7890", "coordenadas exatas"),
        ("-12,3456, -55,7890", "coordenadas exatas"),
        ("-12.34567 -55.78901", "coordenadas exatas"),
        ("-12.345678 / -55.789012", "coordenadas exatas"),
        ("POINT(-55.72 -12.54)", "coordenadas exatas"),
        (
            "POLYGON((-55.72 -12.54, -55.71 -12.54, -55.71 -12.53, -55.72 -12.54))",
            "coordenadas exatas",
        ),
        ("latitude -12.54321", "coordenadas exatas"),
        ("longitude -55.72345", "coordenadas exatas"),
        ("latitude: -12.34567", "coordenadas exatas"),
        ("lon=-55.78901", "coordenadas exatas"),
        ("12°34'56\"S", "coordenadas exatas"),
        ("12°34\u203256.2\u2033S", "coordenadas exatas"),
        ("21L 623456 8654321", "coordenadas exatas"),
    ],
)
def test_detect_pii_in_string_blocks_rural_and_personal_patterns(
    sample: str, expected_fragment: str
) -> None:
    reason = detect_pii_in_string(sample)
    assert reason is not None
    assert expected_fragment.lower() in reason.lower()
    assert sample not in reason


@pytest.mark.parametrize(
    "safe_text",
    [
        "Município de Sorriso (MT) - código IBGE 5107925",
        "Área estimada: 12.3456 ha em bioma Cerrado",
        "Enquadramento PRONAF até 4 módulos fiscais",
        "Valor do CCIR 2025/2026 estimado em R$ 120,00",
        "Renovação do CAF 2026/2027 na EMATER",
        "Matrícula 2026 atualizada no cartório",
        "NIRF/CIB 2026/2027",
        "CIB 2026/2027",
        "NIRF 2026/2027",
        "CIB de 2026",
        "CIB em 2026",
        "NIRF para 2026",
        "CIB ate 2027",
        "CIB no ano 2027",
        "CIB obrigatorio 2026",
        "CIB 2026/27 obrigatório",
        "Taxas: 1.2345, 2.3456",
        "Alíquotas 1,2345, 2,3456",
        "Sistema administrativo estadual para produtores",
        "PORTARIA202601 publicada no DOU",
        "CAF ativo exigido para enquadramento na agricultura familiar",
        "CIB obrigatório conforme atualização cadastral federal",
        "A matrícula atualizada no cartório é conferida pelo banco",
        "Alíquota provisória de 1,76% a partir de março de 2027",
        "ZARC solo AD3 ciclo médio decêndio 28",
    ],
)
def test_detect_pii_in_string_allows_anonymous_domain_text(safe_text: str) -> None:
    assert detect_pii_in_string(safe_text) is None


@pytest.mark.parametrize(
    "forbidden_key",
    [
        "cpf",
        "CPF",
        "cpf_produtor",
        "produtor_cpf",
        "cpf.titular",
        "cpfProdutor",
        "cnpj",
        "car",
        "codigo_car",
        "Código-CAR",
        "car_recibo",
        "ccir",
        "numero_do_ccir",
        "nirf",
        "cib",
        "caf",
        "dap",
        "matricula",
        "Matrícula",
        "imovel_matricula",
        "numero_da_matricula",
        "chave_pix",
        "email",
        "telefone",
        "endereco",
        "Endereço",
        "latitude",
        "longitude",
        "lat",
        "lon",
        "coord_lat",
        "propriedade_lon",
        "geo_coords",
        "coordenadas_propriedade",
        "poligono",
        "geojson",
        "utm",
    ],
)
def test_assert_no_pii_in_mapping_blocks_prohibited_keys(forbidden_key: str) -> None:
    with pytest.raises(ValueError, match="Zero-PII"):
        assert_no_pii_in_mapping({forbidden_key: "valor-qualquer"})


@pytest.mark.parametrize(
    "safe_key",
    [
        "centroid_lat",
        "centroid_lon",
        "lat_centroide",
        "lon_centroide",
        "cargo",
        "carta",
        "codigo_ibge",
        "area_ha",
        "uf",
        "municipio",
        "bioma",
    ],
)
def test_assert_no_pii_in_mapping_allows_safe_keys(safe_key: str) -> None:
    assert_no_pii_in_mapping({safe_key: "valor-seguro"})


@pytest.mark.parametrize(
    "payload",
    [
        {"possui_caf_ativo": "12345"},
        {"possui_caf_ativo": 1},
        {"possui_caf_ativo": None},
        {"possui_car_validado": 987654},
        {"possui_car_validado": "true"},
        {"exploracao_proprietario_ou_familia": "sim"},
        {"exploracao_proprietario_ou_familia": 0},
        {"imovel_em_poligono_secas": "true"},
        {"imovel_em_poligono_secas": 1},
    ],
)
def test_allowlisted_boolean_keys_reject_non_bool_values(payload: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="Zero-PII"):
        assert_no_pii_in_mapping(payload)


def test_allowlisted_boolean_keys_accept_strict_bools() -> None:
    assert_no_pii_in_mapping(
        {
            "possui_caf_ativo": True,
            "possui_car_validado": False,
            "exploracao_proprietario_ou_familia": True,
            "imovel_em_poligono_secas": None,
        }
    )
    assert_no_pii_in_mapping({"imovel_em_poligono_secas": True})


def test_assert_no_pii_in_mapping_scans_nested_structures() -> None:
    nested: dict[str, Any] = {
        "perfil": {
            "detalhes": [
                {"car_code": "MT-5107909-1A2B3C4D5E6F78901234567890ABCDEF"},
            ]
        }
    }
    with pytest.raises(ValueError, match="Campo identificador rejeitado") as exc_info:
        assert_no_pii_in_mapping(nested)
    assert "<chave-omitida>" in str(exc_info.value)
    assert "car_code" not in str(exc_info.value)

    nested_value: dict[str, Any] = {"notas": ("ok", {"texto": "contato produtor@fazenda.com.br"})}
    with pytest.raises(ValueError, match="e-mail") as exc_info:
        assert_no_pii_in_mapping(nested_value)
    assert "produtor@fazenda.com.br" not in str(exc_info.value)


def test_prohibited_pii_keys_contains_core_rural_identifiers() -> None:
    required = {"cpf", "cnpj", "codigo_car", "ccir", "nirf", "cib", "caf", "dap", "matricula"}
    assert required.issubset(PROHIBITED_PII_KEYS)


def test_strict_input_model_accepts_anonymous_rural_payload() -> None:
    payload = _SampleInput(
        codigo_ibge="5107925",
        uf="MT",
        area_ha=Decimal("120.5"),
        observacao="  Simulação anônima de soja  ",
        centroid_lat="-12.54",
        centroid_lon="-55.72",
    )
    assert payload.codigo_ibge == "5107925"
    assert payload.observacao == "Simulação anônima de soja"


def test_strict_input_model_forbids_extra_fields_and_pii() -> None:
    with pytest.raises(ValidationError):
        _SampleInput.model_validate(
            {
                "codigo_ibge": "5107925",
                "uf": "MT",
                "area_ha": "120.5",
                "campo_desconhecido": "x",
            }
        )

    with pytest.raises(ValidationError, match="Zero-PII"):
        _SampleInput.model_validate(
            {
                "codigo_ibge": "5107925",
                "uf": "MT",
                "area_ha": "120.5",
                "observacao": "Recibo MT-5107909-1A2B3C4D5E6F78901234567890ABCDEF",
            }
        )

    with pytest.raises(ValidationError, match="Zero-PII"):
        _SampleInput.model_validate(
            {
                "codigo_ibge": "5107925",
                "uf": "MT",
                "area_ha": "120.5",
                "ccir": "1234567890123",
            }
        )


def test_strict_output_model_is_frozen_and_forbids_extra() -> None:
    out = _SampleOutput(resumo="ok", valor=Decimal("10.00"))
    with pytest.raises(ValidationError):
        out.resumo = "mutado"

    with pytest.raises(ValidationError):
        _SampleOutput.model_validate({"resumo": "ok", "valor": "10.00", "extra": 1})


def test_validation_error_semicolon_pii_and_exact_fs_prefixes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from ecobr_core.mcp import format_validation_error

    import campo_br.catalog._fs as fs_mod
    from campo_br.core.zero_pii import CAMPO_ZERO_PII_POLICY

    secret_cpf = "123.456.789-01"
    with pytest.raises(ValidationError) as exc_info:
        _SampleInput.model_validate(
            {
                "codigo_ibge": "5107925",
                "uf": "MT",
                "area_ha": "120.5",
                "observacao": f"ok; {secret_cpf}",
            }
        )
    formatted = format_validation_error(exc_info.value, policy=CAMPO_ZERO_PII_POLICY)
    assert secret_cpf not in formatted
    assert "Zero-PII" in formatted

    # Exact prefix check: http_get_bytes_with_backoff only converts HTTP limit prefix
    monkeypatch.setattr(
        fs_mod,
        "http_get_bytes",
        lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("Resposta HTTP excedeu limite (10).")),
    )
    with pytest.raises(RuntimeError, match="Resposta HTTP excedeu limite"):
        fs_mod.http_get_bytes_with_backoff("https://dados.gov.br/test")

    monkeypatch.setattr(
        fs_mod,
        "http_get_bytes",
        lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("Download excedeu limite (10).")),
    )
    with pytest.raises(ValueError, match="Download excedeu limite"):
        fs_mod.http_get_bytes_with_backoff("https://dados.gov.br/test")

    # Exact prefix check: stream_https_to_file_nofollow only converts Download limit prefix
    monkeypatch.setattr(
        fs_mod,
        "download_https_to_file",
        lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("Download excedeu limite (10).")),
    )
    with pytest.raises(RuntimeError, match="Download excedeu limite"):
        fs_mod.stream_https_to_file_nofollow("https://dados.gov.br/test", tmp_path / "x.bin")

    monkeypatch.setattr(
        fs_mod,
        "download_https_to_file",
        lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("Resposta HTTP excedeu limite (10).")),
    )
    with pytest.raises(ValueError, match="Resposta HTTP excedeu limite"):
        fs_mod.stream_https_to_file_nofollow("https://dados.gov.br/test", tmp_path / "x.bin")
