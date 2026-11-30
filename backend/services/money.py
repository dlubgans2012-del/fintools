"""Exact application money values and SQLAlchemy storage adapters."""

import re
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext

from sqlalchemy.types import Integer, Text, TypeDecorator

MAX_MINOR = 2**63 - 1  # The opposite sign must still fit for a reversal.
DECIMAL_CONTEXT = Context(prec=50, rounding=ROUND_HALF_EVEN)
MINOR_PATTERN = r"(?:0|-?[1-9][0-9]{0,18})"
DECIMAL_PATTERN = r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?"


class MoneyError(ValueError):
    pass


def validate_minor(value: int) -> int:
    if type(value) is not int:
        raise MoneyError("invalid_minor_units")
    if not -MAX_MINOR <= value <= MAX_MINOR:
        raise MoneyError("int64_overflow")
    return value


def parse_minor(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(MINOR_PATTERN, value):
        raise MoneyError("invalid_minor_units")
    return validate_minor(int(value))


def canonical_decimal(value: str | Decimal | int) -> str:
    if isinstance(value, str):
        if len(value) > 58 or not re.fullmatch(DECIMAL_PATTERN, value):
            raise MoneyError("invalid_decimal")
        value = Decimal(value)
    elif type(value) is int:
        value = Decimal(value)
    if not isinstance(value, Decimal) or not value.is_finite():
        raise MoneyError("invalid_decimal")
    if value.is_zero():
        return "0"
    if value.adjusted() >= 38 or value.adjusted() < -18:
        raise MoneyError("decimal_precision")
    # Check scale before formatting, even when Decimal was constructed internally.
    parts = value.as_tuple()
    digits = parts.digits
    significant_length = len(digits)
    while digits[significant_length - 1] == 0:
        significant_length -= 1
    trailing = len(digits) - significant_length
    if significant_length > 38 or parts.exponent + trailing < -18:
        raise MoneyError("decimal_precision")
    canonical = Decimal(
        (parts.sign, digits[:significant_length], parts.exponent + trailing)
    )
    return format(canonical, "f")


def round_money(value: str, exponent: int) -> tuple[int, str]:
    """Round explicitly at an amount boundary, returning minor units and fixed text."""
    if not 0 <= exponent <= 18:
        raise MoneyError("invalid_exponent")
    with localcontext(DECIMAL_CONTEXT):
        amount = Decimal(canonical_decimal(value))
        rounded = amount.quantize(Decimal(1).scaleb(-exponent))
        minor = validate_minor(int(rounded.scaleb(exponent)))
        return minor, format(rounded.copy_abs() if minor == 0 else rounded, "f")


class MoneyMinor(TypeDecorator):
    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else validate_minor(value)

    def process_result_value(self, value, dialect):
        return None if value is None else validate_minor(value)


class DecimalText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else canonical_decimal(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if not isinstance(value, str) or canonical_decimal(value) != value:
            raise MoneyError("noncanonical_decimal")
        return Decimal(value)
