"""Utilitários de aritmética exata com ``Decimal`` e ``ROUND_HALF_UP`` (zero ``float``)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0.00")
ONE = Decimal("1")
CEM = Decimal("100")
CENTAVOS = Decimal("0.01")
PCT_SCALE = Decimal("0.01")

type DecimalInput = Decimal | int | str


def parse_decimal(value: DecimalInput, *, field_name: str = "valor") -> Decimal:
    """Converte ``Decimal``, ``int`` ou ``str`` em ``Decimal`` finito (rejeita ``float``/``bool``).

    Aceita formato decimal padrão (``"1234.56"``) e brasileiro (``"1.234,56"`` / ``"1234,56"``),
    além de prefixo opcional ``"R$"``.
    """
    if isinstance(value, bool):
        raise TypeError(f"Campo '{field_name}' não aceita booleano; use Decimal, int ou str.")
    if isinstance(value, float):
        raise TypeError(
            f"Campo '{field_name}' rejeitou float para preservar aritmética exata; "
            "use Decimal, int ou str."
        )
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"Campo '{field_name}' deve ser um Decimal finito.")
        return value
    if not isinstance(value, str):
        raise TypeError(f"Campo '{field_name}' com tipo inválido: {type(value).__name__}.")

    if "_" in value:
        raise ValueError(f"Campo '{field_name}' possui separador '_' inválido.")

    cleaned = value.replace("\u00a0", " ").strip()
    if not cleaned:
        raise ValueError(f"Campo '{field_name}' está vazio.")

    sign = ""
    if cleaned[0] in ("+", "-"):
        sign = cleaned[0]
        cleaned = cleaned[1:].strip()

    if cleaned.upper().startswith("R$"):
        cleaned = cleaned[2:].strip()

    if not cleaned:
        raise ValueError(f"Campo '{field_name}' está vazio.")

    if cleaned[0] in ("+", "-"):
        if sign:
            raise ValueError(f"Campo '{field_name}' possui sinal duplicado.")
        sign = cleaned[0]
        cleaned = cleaned[1:].strip()

    cleaned = sign + cleaned.replace(" ", "")
    if not cleaned or cleaned in ("+", "-"):
        raise ValueError(f"Campo '{field_name}' está vazio.")

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        if cleaned.count(",") > 1:
            raise ValueError(f"Campo '{field_name}' possui formato decimal inválido.")
        cleaned = cleaned.replace(",", ".")

    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Campo '{field_name}' não pôde ser convertido para Decimal.") from exc

    if not dec.is_finite():
        raise ValueError(f"Campo '{field_name}' deve ser um Decimal finito.")
    return dec


def _normalize_signed_zero(value: Decimal) -> Decimal:
    return value.copy_abs() if value == 0 else value


def quantize_brl(value: DecimalInput) -> Decimal:
    """Arredonda um valor monetário em reais para 2 casas decimais (``ROUND_HALF_UP``)."""
    dec = parse_decimal(value, field_name="valor_brl")
    return _normalize_signed_zero(dec.quantize(CENTAVOS, rounding=ROUND_HALF_UP))


def quantize_pct(value: DecimalInput, places: int = 2) -> Decimal:
    """Arredonda um percentual para ``places`` casas decimais (``ROUND_HALF_UP``)."""
    if isinstance(places, bool) or not isinstance(places, int) or places < 0:
        raise ValueError("Número de casas decimais 'places' deve ser um inteiro não negativo.")
    dec = parse_decimal(value, field_name="percentual")
    quantum = Decimal(1).scaleb(-places)
    return _normalize_signed_zero(dec.quantize(quantum, rounding=ROUND_HALF_UP))


def to_cents(value: DecimalInput) -> int:
    """Converte um valor monetário para centavos inteiros exatos (paridade com ``BigInt`` JS)."""
    return int(quantize_brl(value) * CEM)


def format_brl(value: DecimalInput) -> str:
    """Formata um valor monetário no padrão brasileiro (ex.: ``R$ 1.234,56``)."""
    quantized = quantize_brl(value)
    neg = quantized < ZERO
    abs_q = -quantized if neg else quantized
    raw = f"{abs_q:,.2f}"
    br = raw.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"-R$ {br}" if neg else f"R$ {br}"


__all__ = [
    "CEM",
    "CENTAVOS",
    "ONE",
    "PCT_SCALE",
    "ZERO",
    "DecimalInput",
    "format_brl",
    "parse_decimal",
    "quantize_brl",
    "quantize_pct",
    "to_cents",
]
