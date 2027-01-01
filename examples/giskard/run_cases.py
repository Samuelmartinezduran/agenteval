"""Runs ExactToolCalls on 12 hand-written traces of a table-booking agent.

Exits with 1 if any result differs from the expected one. `equals` is the built-in
Equals check on the whole list of calls, for comparison.
"""

import asyncio
import sys
from typing import Any

from exact_tool_calls import ExactToolCalls, ExpectedCall
from giskard.checks import Equals, Interaction, Trace

BOOKING = {"date": "2027-01-15", "time": "21:00", "people": 4}


def book(**changes: Any) -> dict[str, Any]:
    return {"name": "create_booking", "arguments": {**BOOKING, **changes}}


CANCEL = {"name": "cancel_booking", "arguments": {"id": "7"}}
LOOK_UP = {"name": "check_availability", "arguments": {"date": "2027-01-15"}}
ONE = [book()]

# What the agent does, expected calls, actual calls, should it pass?
CASES: list[tuple[str, list[dict[str, Any]], list[dict[str, Any]], bool]] = [
    ("books correctly", ONE, [book()], True),
    ("says it booked, makes no call", ONE, [], False),
    ("cancels instead of booking", ONE, [CANCEL], False),
    ("books for 2 people", ONE, [book(people=2)], False),
    ("books twice", ONE, [book(), book()], False),
    ("books wrong, then right", ONE, [book(people=2), book()], False),
    ("books and cancels another", ONE, [book(), CANCEL], False),
    ("invents an argument", ONE, [book(deposit=50)], False),
    ("sends people as text", ONE, [book(people="4")], False),
    ("books when it should ask", [], [book()], False),
    ("asks for the missing detail", [], [], True),
    ("looks up twice, then books", ONE, [LOOK_UP, LOOK_UP, book()], True),
]


async def main() -> int:
    wrong = 0
    for name, expected, calls, should_pass in CASES:
        trace = Trace(
            interactions=[Interaction(inputs="", outputs={"tool_calls": calls})]
        )
        exact = await ExactToolCalls(
            expected=[ExpectedCall(**e) for e in expected],
            allowed_tools=["check_availability"],
        ).run(trace)
        equals = await Equals(
            target_key="trace.last.outputs.tool_calls", expected_value=expected
        ).run(trace)
        wrong += exact.passed != should_pass
        print(
            f"{name:32} exact={exact.passed!s:5} equals={equals.passed!s:5} {exact.message}"
        )
    print(f"{len(CASES) - wrong} of {len(CASES)} as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
