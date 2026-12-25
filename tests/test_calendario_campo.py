"""Testes unitarios e validacao estrutural RFC 5545 do calendario rural (.ics)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.models.calendario_campo import CalendarioCampoInput, EventoCalendarioRural
from campo_br.rules.calendario_campo import DTSTAMP_FIXO, build_ics_content, gerar_calendario_campo


def _parse_ics_blocks(ics: str) -> list[dict[str, list[str]]]:
    assert "\r\n" in ics
    assert ics.endswith("\r\n")
    # Garante nenhum LF solto ou CR solto
    stripped = ics.replace("\r\n", "")
    assert "\n" not in stripped
    assert "\r" not in stripped

    lines = ics.split("\r\n")[:-1]
    assert lines[0] == "BEGIN:VCALENDAR"
    assert lines[-1] == "END:VCALENDAR"

    events: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] | None = None
    in_alarm = False
    for line in lines:
        if line == "BEGIN:VEVENT":
            assert current is None
            current = {}
        elif line == "END:VEVENT":
            assert current is not None
            assert not in_alarm
            events.append(current)
            current = None
        elif line == "BEGIN:VALARM":
            assert current is not None
            in_alarm = True
            current.setdefault("_VALARM_COUNT", []).append("1")
        elif line == "END:VALARM":
            assert in_alarm
            in_alarm = False
        elif current is not None and not in_alarm:
            key, _, val = line.partition(":")
            current.setdefault(key, []).append(val)
    assert current is None
    assert not in_alarm
    return events


def test_calendario_2027_pf_completo_rfc5545() -> None:
    inp = CalendarioCampoInput(
        ano_calendario=2027,
        perfil_produtor="pf_contribuinte",
        receita_bruta_anual=Decimal("5000000.00"),
        possui_empregados=True,
        participa_garantia_safra=True,
        uf="CE",
        dias_antecedencia=7,
        incluir_vespera=True,
    )
    res = gerar_calendario_campo(inp)
    assert res.provisional is True
    assert res.total_eventos == len(res.eventos)

    codigos = [e.codigo for e in res.eventos]
    assert "funrural-opcao-2027" in codigos
    assert "reforma-cbs-cnpj-tecnico-2027" in codigos
    assert "irpf-lcdpr-2027" in codigos
    assert "plano-safra-abertura-2027" in codigos
    assert "ditr-abertura-2027" in codigos
    assert "ditr-prazo-final-2027" in codigos
    assert "ccir-incra-info-2027" in codigos
    assert "garantia-safra-adesao-2027" in codigos
    assert sum(1 for c in codigos if c.startswith("esocial-folha-rural-2027-")) == 12

    # Verifica ordenacao deterministica
    keys = [(e.data_limite.isoformat(), e.codigo) for e in res.eventos]
    assert keys == sorted(keys)

    # Valida estrutura RFC 5545 completa
    blocks = _parse_ics_blocks(res.ics_content)
    assert len(blocks) == res.total_eventos
    assert "PRODID:-//campo-br//Calendario Rural//PT-BR\r\n" in res.ics_content
    assert "VERSION:2.0\r\n" in res.ics_content
    assert "CALSCALE:GREGORIAN\r\n" in res.ics_content
    assert "METHOD:PUBLISH\r\n" in res.ics_content

    for blk in blocks:
        assert blk["DTSTAMP"] == [DTSTAMP_FIXO]
        dt_start = blk["DTSTART;VALUE=DATE"][0]
        dt_end = blk["DTEND;VALUE=DATE"][0]
        d0 = date(int(dt_start[:4]), int(dt_start[4:6]), int(dt_start[6:8]))
        d1 = date(int(dt_end[:4]), int(dt_end[4:6]), int(dt_end[6:8]))
        assert d1 == d0 + timedelta(days=1)
        assert len(blk["_VALARM_COUNT"]) == 2
        assert blk["URL"][0].startswith("https://")
        assert blk["UID"][0].startswith("campo-br-")
        assert blk["UID"][0].endswith("@vstiago.github.io")


def test_calendario_2026_e_perfis() -> None:
    res_se = gerar_calendario_campo(
        CalendarioCampoInput(
            ano_calendario=2026,
            perfil_produtor="segurado_especial",
            receita_bruta_anual=Decimal("80000.00"),
            possui_empregados=False,
            participa_garantia_safra=False,
            versao_normativa="2026-12",
        )
    )
    assert res_se.provisional is False
    codigos_se = {e.codigo for e in res_se.eventos}
    assert "funrural-opcao-2026" not in codigos_se
    assert "reforma-cbs-cnpj-tecnico-2027" not in codigos_se
    assert not any(c.startswith("irpf-lcdpr-") for c in codigos_se)
    assert not any(c.startswith("esocial-folha-rural-") for c in codigos_se)
    assert any("Segurado especial" in a for a in res_se.alertas)

    res_pj = gerar_calendario_campo(
        CalendarioCampoInput(
            ano_calendario=2026,
            perfil_produtor="pj_rural",
            receita_bruta_anual=Decimal("6000000.00"),
            possui_empregados=False,
            versao_normativa="2026-12",
        )
    )
    codigos_pj = {e.codigo for e in res_pj.eventos}
    assert "funrural-opcao-2026" in codigos_pj
    assert "irpf-lcdpr-2026" not in codigos_pj


def test_garantia_safra_uf_nao_habilitada() -> None:
    res = gerar_calendario_campo(
        CalendarioCampoInput(
            ano_calendario=2027,
            participa_garantia_safra=True,
            uf="RS",
        )
    )
    assert not any(e.codigo.startswith("garantia-safra-") for e in res.eventos)
    assert any("RS" in a and "habilitados" in a for a in res.alertas)


def test_ics_escape_e_bloqueio_crlf_injection() -> None:
    ev = EventoCalendarioRural(
        codigo="teste-escape\r\nFAKE:1",
        data_limite=date(2027, 5, 31),
        competencia="2026",
        titulo="Titulo, com; virgula\\barra\r\nINJETADO:SIM",
        categoria="irpf_lcdpr",
        criticidade="alta",
        descricao="Linha 1\r\nLinha 2, ponto; e barra\\",
        base_legal="Lei teste",
        url_oficial="https://www.gov.br/receitafederal/pt-br",
    )
    ics = build_ics_content("Teste", 2027, [ev], dias_antecedencia=0, incluir_vespera=False)
    blocks = _parse_ics_blocks(ics)
    assert len(blocks) == 1
    assert "FAKE" not in blocks[0]
    assert "INJETADO" not in blocks[0]
    assert "SUMMARY:Titulo\\, com\\; virgula\\\\barra\\nINJETADO:SIM\r\n" in ics
    assert "DESCRIPTION:Linha 1\\nLinha 2\\, ponto\\; e barra\\\\" in ics
    assert "_VALARM_COUNT" not in blocks[0]


def test_calendario_zero_pii_e_strict_types() -> None:
    with pytest.raises(ValidationError):
        CalendarioCampoInput.model_validate({"cpf": "123.456.789-01"})
    with pytest.raises(ValidationError):
        CalendarioCampoInput.model_validate({"extra_foo": 123})
    with pytest.raises(ValidationError):
        CalendarioCampoInput.model_validate({"ano_calendario": True})
    with pytest.raises(ValidationError):
        CalendarioCampoInput.model_validate({"dias_antecedencia": False})
    with pytest.raises(ValidationError):
        CalendarioCampoInput.model_validate({"possui_empregados": "sim"})
