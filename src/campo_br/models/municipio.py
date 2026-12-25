"""Modelo Pydantic v2 estrito do registro municipal agropecuário (Zero-PII)."""

from __future__ import annotations

from decimal import Decimal

from pydantic import Field

from campo_br.models._base import StrictOutputModel, UfBrasil


class MunicipioAgro(StrictOutputModel):
    """Registro municipal consolidado para os motores rurais do campo-br."""

    code_muni: int = Field(ge=1000000, le=9999999)
    name: str = Field(min_length=1)
    uf: UfBrasil
    centroid_lat: float = Field(ge=-90.0, le=90.0)
    centroid_lon: float = Field(ge=-180.0, le=180.0)
    mf_ha: Decimal = Field(gt=0)
    fmp_ha: Decimal = Field(gt=0)
    mf_source: str = Field(min_length=1)
    bioma: str = Field(min_length=1)
    amazonia_legal: bool
    sudene: bool
    semiarido: bool
    s2id_seca_count: int = Field(ge=0)
    s2id_excesso_hidrico_count: int = Field(ge=0)
    s2id_seca_ultimo_ano: int | None = None
    adapta_drought_present: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_2030_pess: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_2050_pess: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_class: str | None = None


__all__ = ["MunicipioAgro"]
