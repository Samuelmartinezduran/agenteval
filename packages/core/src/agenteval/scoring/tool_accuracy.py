"""Puntuación determinista de tool accuracy (0-100).

Reglas (documentadas para que sean fáciles de ajustar/contribuir):

- Se espera ``expected.tool`` (una única llamada):
    - exactamente 1 llamada a ``expected.tool``, sin llamadas no permitidas,
      con los ``params`` esperados y sin argumentos no declarados -> 100
    - exactamente 1 llamada a ``expected.tool``, sin llamadas no permitidas,
      pero con ``params`` incorrectos/incompletos o con argumentos que no
      están declarados en su ``ToolDefinition.parameters`` -> 50
    - 0 llamadas a ``expected.tool``, más de 1 llamada a ``expected.tool``,
      o alguna llamada a otra herramienta que no esté en ``allowed_tools`` -> 0
- NO se espera ninguna tool principal (``expected.tool is None``):
    - ninguna llamada (o solo llamadas a ``allowed_tools``) -> 100
    - cualquier llamada fuera de ``allowed_tools`` -> 0

``expected.allowed_tools`` permite herramientas auxiliares (p. ej.
``check_availability``) cualquier número de veces sin penalizar, pero nunca
tolera repetir ``expected.tool``.

La validación de argumentos no declarados solo aplica si la ``ToolDefinition``
del caso declara ``parameters`` (como mapa plano ``{city: {type: string}}`` o
como JSON Schema con ``properties``). Un parámetro opcional declarado pero no
listado en ``expected.params`` no se penaliza.

El matching de params comprueba que cada key esperada esté presente y su valor
coincida tras normalizar (comparación case-insensitive y trim para strings).

Además de la igualdad exacta, un valor esperado puede ser un matcher: un dict
de una sola clave ``{"contains": "texto"}`` o ``{"regex": "patrón"}``. Ambos son
case-insensitive y se aplican sobre el valor real convertido a string.
"""

from __future__ import annotations

import re
from typing import Any

from ..models import ExpectedBehavior, ToolCall, ToolDefinition

CORRECT_TOOL_WRONG_PARAMS = 50.0

_JSON_SCHEMA_KEYS = {
    "type",
    "properties",
    "required",
    "additionalProperties",
    "description",
    "title",
    "$schema",
}


def is_json_schema_parameters(parameters: dict[str, Any]) -> bool:
    """Detecta si ``parameters`` es un JSON Schema (con ``properties``) o un mapa plano."""

    props = parameters.get("properties")
    if not isinstance(props, dict):
        return False
    if parameters.get("type") == "object":
        return True
    return (
        bool(props)
        and set(parameters).issubset(_JSON_SCHEMA_KEYS)
        and all(isinstance(v, dict) for v in props.values())
    )


def _extract_declared_params(parameters: dict[str, Any]) -> set[str] | None:
    if not parameters:
        return None
    if is_json_schema_parameters(parameters):
        props = parameters["properties"]
        return set(props.keys()) if props else None
    if parameters.get("type") == "object" and set(parameters).issubset(_JSON_SCHEMA_KEYS):
        return None
    return set(parameters.keys())


def _declared_params(tool_name: str, tools: list[ToolDefinition] | None) -> set[str] | None:
    if not tools:
        return None
    tool_def = next((t for t in tools if t.name == tool_name), None)
    if tool_def is None:
        return None
    return _extract_declared_params(tool_def.parameters)


def _unique_names(calls: list[ToolCall]) -> list[str]:
    return list(dict.fromkeys(c.name for c in calls))


def _normalize(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().lower()
    return value


def _value_matches(exp_value: Any, actual_value: Any) -> bool:
    if isinstance(exp_value, dict) and len(exp_value) == 1:
        key, arg = next(iter(exp_value.items()))
        if key == "contains":
            return str(arg).lower() in str(actual_value).lower()
        if key == "regex":
            # Una regex mal formada en la suite no debe tumbar el run entero:
            # se trata como "no coincide" (el caso puntúa como params incorrectos).
            try:
                return re.search(str(arg), str(actual_value), re.IGNORECASE) is not None
            except re.error:
                return False
    return _normalize(actual_value) == _normalize(exp_value)


def _format_list(singular: str, plural: str, items: list[str]) -> str:
    label = singular if len(items) == 1 else plural
    return f"{label}: {', '.join(items)}"


def evaluate_tool_accuracy(
    expected: ExpectedBehavior,
    tool_calls: list[ToolCall],
    tools: list[ToolDefinition] | None = None,
) -> tuple[float, str]:
    """Devuelve ``(score, motivo)``; ``motivo`` va vacío cuando el score es 100."""

    # Caso "no debería llamar a ninguna tool principal".
    if expected.tool is None:
        allowed = set(expected.allowed_tools)
        unexpected = [c for c in tool_calls if c.name not in allowed]
        if not unexpected:
            return 100.0, ""
        names = _unique_names(unexpected)
        if allowed:
            return 0.0, _format_list("llamada no permitida", "llamadas no permitidas", names)
        return 0.0, f"no se esperaba ninguna tool, pero llamó a {', '.join(names)}"

    # allowed_tools nunca tolera repetir la herramienta esperada.
    allowed = set(expected.allowed_tools) - {expected.tool}
    matching = [c for c in tool_calls if c.name == expected.tool]
    unexpected = [c for c in tool_calls if c.name != expected.tool and c.name not in allowed]

    if not matching:
        if unexpected:
            names = _unique_names(unexpected)
            return 0.0, f"se esperaba {expected.tool}, pero llamó a {', '.join(names)}"
        return 0.0, f"no se llamó a {expected.tool}"

    if len(matching) > 1:
        reason = f"{expected.tool} llamada {len(matching)} veces, se esperaba 1"
        if unexpected:
            names = _unique_names(unexpected)
            reason += f"; también llamó a {', '.join(names)}"
        return 0.0, reason

    if unexpected:
        names = _unique_names(unexpected)
        return 0.0, _format_list(
            "llamada extra no permitida", "llamadas extra no permitidas", names
        )

    call = matching[0]
    declared = _declared_params(expected.tool, tools)
    undeclared = (
        [k for k in call.arguments if k not in declared] if declared is not None else []
    )
    missing = [k for k in expected.params if k not in call.arguments]
    mismatched = [
        k
        for k, exp_value in expected.params.items()
        if k in call.arguments and not _value_matches(exp_value, call.arguments[k])
    ]

    if not undeclared and not missing and not mismatched:
        return 100.0, ""

    reasons: list[str] = []
    if undeclared:
        reasons.append(
            _format_list("parámetro no declarado", "parámetros no declarados", undeclared)
        )
    if missing:
        reasons.append(_format_list("falta parámetro", "faltan parámetros", missing))
    if mismatched:
        reasons.append(_format_list("parámetro incorrecto", "parámetros incorrectos", mismatched))
    return CORRECT_TOOL_WRONG_PARAMS, "; ".join(reasons)


def score_tool_accuracy(
    expected: ExpectedBehavior,
    tool_calls: list[ToolCall],
    tools: list[ToolDefinition] | None = None,
) -> float:
    score, _ = evaluate_tool_accuracy(expected, tool_calls, tools)
    return score
