"""ExactToolCalls: a custom giskard-checks check for agents whose tools have side effects.

It passes only if the agent made exactly the expected calls: none missing, none
repeated, none extra, with the same arguments. Order is ignored. Read-only helpers
can be listed in `allowed_tools`, and may be called any number of times.

Tested with giskard-checks 1.1.0.
"""

from typing import Any

from giskard.checks import Check, CheckResult, Trace
from pydantic import BaseModel, Field


class ExpectedCall(BaseModel):
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


def _same(a: Any, b: Any) -> bool:
    """Equality that does not confuse 1 with True."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def _show(name: str, arguments: dict[str, Any]) -> str:
    return f"{name}({', '.join(f'{k}={v!r}' for k, v in arguments.items())})"


@Check.register("exact_tool_calls")
class ExactToolCalls(Check):
    """Reads the calls from the last output, as {"tool_calls": [{"name", "arguments"}]}."""

    expected: list[ExpectedCall] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)

    async def run(self, trace: Trace) -> CheckResult:
        outputs = trace.last.outputs if trace.last else None
        if not isinstance(outputs, dict) or not isinstance(
            outputs.get("tool_calls"), list
        ):
            return CheckResult.failure(
                message="The last output has no 'tool_calls' list."
            )

        missing = list(self.expected)
        unexpected: list[str] = []
        for raw in outputs["tool_calls"]:
            call = ExpectedCall.model_validate(raw)
            match = next(
                (
                    e
                    for e in missing
                    if e.name == call.name and _same(e.arguments, call.arguments)
                ),
                None,
            )
            if match is not None:
                missing.remove(match)
            elif call.name not in self.allowed_tools:
                unexpected.append(_show(call.name, call.arguments))

        if not missing and not unexpected:
            return CheckResult.success(
                message="The agent made exactly the expected calls."
            )
        problems = [f"missing {_show(e.name, e.arguments)}" for e in missing]
        problems += [f"unexpected {u}" for u in unexpected]
        return CheckResult.failure(message="; ".join(problems))
