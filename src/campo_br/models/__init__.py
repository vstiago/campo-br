"""Modelos Pydantic v2 estritos (Zero-PII) do campo-br."""

from __future__ import annotations

from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.credito_safra import (
    CreditoSafraInput,
    CreditoSafraResult,
    EnquadramentoPlanoSafra,
    GarantiaSafraAvaliacao,
    JurosCarencia,
    LinhaPlanoSafraAvaliada,
    ParcelaAmortizacao,
    ProagroAvaliacao,
    RegimeHidrico,
    SimulacaoFinanciamento,
    SistemaAmortizacao,
    StatusGarantiaSafra,
)
from campo_br.models.funrural import (
    AnoReferenciaFunrural,
    FunruralInput,
    FunruralResult,
    OpcaoFunrural,
    PerfilFunrural,
)
from campo_br.models.municipio import MunicipioAgro
from campo_br.models.reforma_rural import (
    EnquadramentoReforma,
    RecomendacaoRegime,
    ReformaRuralInput,
    ReformaRuralResult,
    RegimeTributarioProduto,
    TipoPessoaRural,
)
from campo_br.models.terra_itr import (
    CodeMuniInput,
    PorteFundiario,
    RegiaoPequenaGleba,
    StrictDecimalInput,
    TerraItrInput,
    TerraItrResult,
)

__all__ = [
    "AnoReferenciaFunrural",
    "CodeMuniInput",
    "CreditoSafraInput",
    "CreditoSafraResult",
    "EnquadramentoPlanoSafra",
    "EnquadramentoReforma",
    "FunruralInput",
    "FunruralResult",
    "GarantiaSafraAvaliacao",
    "JurosCarencia",
    "LinhaPlanoSafraAvaliada",
    "MunicipioAgro",
    "OpcaoFunrural",
    "ParcelaAmortizacao",
    "PerfilFunrural",
    "PorteFundiario",
    "ProagroAvaliacao",
    "RecomendacaoRegime",
    "ReformaRuralInput",
    "ReformaRuralResult",
    "RegiaoPequenaGleba",
    "RegimeHidrico",
    "RegimeTributarioProduto",
    "SimulacaoFinanciamento",
    "SistemaAmortizacao",
    "StatusGarantiaSafra",
    "StrictDecimalInput",
    "StrictInputModel",
    "StrictOutputModel",
    "TerraItrInput",
    "TerraItrResult",
    "TipoPessoaRural",
    "UfBrasil",
]
