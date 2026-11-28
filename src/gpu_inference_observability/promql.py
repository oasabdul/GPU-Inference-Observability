"""Conservative PromQL syntax checks.

This module is deliberately not a PromQL parser. It catches common structural
mistakes (unbalanced delimiters, empty expressions, malformed range selectors,
dangling operators) without pretending to replace ``promtool``. Tests run
``promtool check rules`` when the binary is available.
"""

from __future__ import annotations

import re

_RANGE = re.compile(r"\[([^\]]*)\]")
_RANGE_CONTENT = re.compile(
    r"^(?:(?:\d+(?:ms|s|m|h|d|w|y))+)(?:\s*:\s*(?:\d+(?:ms|s|m|h|d|w|y))+)?$"
)
_GRAFANA_VAR = re.compile(r"^\$__?[A-Za-z][A-Za-z0-9_]*$")
_TRAILING_OPERATOR = re.compile(r"(?:[-+*/%^]|==|!=|>=|<=|>|<|=~|!~|=|\band\b|\bor\b|\bunless\b)$")
_DOUBLE_COMMA = re.compile(r",\s*,")
_EMPTY_BY = re.compile(r"\b(?:by|without)\s*\(\s*\)")
_BRACKETS = {")": "(", "]": "[", "}": "{"}


class PromQLValidationError(ValueError):
    """Raised when an expression fails the conservative syntax checks."""

    def __init__(self, expression: str, reason: str) -> None:
        self.expression = expression
        self.reason = reason
        super().__init__(f"invalid PromQL ({reason}): {expression}")


def _mask_strings(expression: str) -> str:
    chars = list(expression)
    quote: str | None = None
    escaped = False
    for index, char in enumerate(expression):
        if quote is None:
            if char in {'"', "'", "`"}:
                quote = char
                chars[index] = "x"
            continue
        if char == "\\" and quote != "`" and not escaped:
            escaped = True
            chars[index] = "x"
            continue
        if char == quote and not escaped:
            quote = None
            chars[index] = "x"
            continue
        chars[index] = "x"
        escaped = False
    if quote is not None:
        raise PromQLValidationError(expression, "unterminated string literal")
    return "".join(chars)


def validate_expression(expression: str) -> None:
    """Raise :class:`PromQLValidationError` for obvious syntax errors."""

    text = expression.strip()
    if not text:
        raise PromQLValidationError(expression, "expression is empty")

    masked = _mask_strings(text)
    stack: list[str] = []
    for char in masked:
        if char in "([{":
            stack.append(char)
        elif char in ")]}":
            if not stack or stack[-1] != _BRACKETS[char]:
                raise PromQLValidationError(expression, f"unbalanced {char!r}")
            stack.pop()
    if stack:
        raise PromQLValidationError(expression, f"unclosed {stack[-1]!r}")

    if _DOUBLE_COMMA.search(masked):
        raise PromQLValidationError(expression, "empty function argument")
    if _EMPTY_BY.search(masked):
        raise PromQLValidationError(expression, "empty aggregation grouping")
    if re.search(r"\b(and|or|unless)\b\s*$", masked):
        raise PromQLValidationError(expression, "expression ends with a binary operator")
    if re.match(r"^\s*(and|or|unless)\b", masked):
        raise PromQLValidationError(expression, "expression starts with a binary operator")
    if _TRAILING_OPERATOR.search(masked.rstrip()):
        raise PromQLValidationError(expression, "expression ends with an operator")

    for match in _RANGE.finditer(masked):
        content = match.group(1).strip()
        if not content:
            raise PromQLValidationError(expression, "empty range selector")
        if _GRAFANA_VAR.fullmatch(content):
            continue
        if not _RANGE_CONTENT.fullmatch(content):
            raise PromQLValidationError(expression, f"invalid range selector [{content}]")


def validate_expressions(expressions: list[str]) -> None:
    for expression in expressions:
        validate_expression(expression)
