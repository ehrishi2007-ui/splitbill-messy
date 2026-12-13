from decimal import Decimal, InvalidOperation


def parse_paise(value) -> int:
    """Parse a rupee amount into integer paise, rejecting non-numeric or >2-decimal inputs."""
    if isinstance(value, bool) or value is None:
        raise ValueError("amount")
    if isinstance(value, str):
        text = value.strip()
    elif isinstance(value, (int, float)):
        text = str(value)
    else:
        raise ValueError("amount")
    if not text:
        raise ValueError("amount")
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("amount") from exc
    if not dec.is_finite():
        raise ValueError("amount")
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError("amount")
    return int((dec * 100).to_integral_exact())


def format_paise(paise: int) -> str:
    """Format integer paise as a two-decimal-place rupee string."""
    sign = "-" if paise < 0 else ""
    whole = abs(paise)
    return f"{sign}{whole // 100}.{whole % 100:02d}"


def to_float(value):
    if isinstance(value, str):
        value = value.strip().replace("Rs", "").replace("₹", "")
    return float(value)


def round_rupees(value):
    return round(to_float(value), 2)


def as_money(value):
    return format_paise(parse_paise(value))
