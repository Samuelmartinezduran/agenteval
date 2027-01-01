# ExactToolCalls for giskard-checks

A custom check for [giskard-checks](https://github.com/Giskard-AI/giskard-oss), for agents whose tools have side effects, such as bookings, payments or emails.

It passes only if the agent made exactly the expected calls: none missing, repeated or extra, and with the same arguments. Order is ignored. Read-only helpers go in `allowed_tools`. When it fails, it says which calls were missing or unexpected.

```python
ExactToolCalls(
    expected=[
        ExpectedCall(
            name="create_booking", arguments={"date": "2027-01-15", "people": 4}
        )
    ],
    allowed_tools=["check_availability"],
)
```

It reads the last output, which must look like `{"tool_calls": [{"name": "...", "arguments": {...}}]}`.

## Why not Equals?

The built-in `Equals` on the whole list of calls gives the same result in 11 of the 12 cases here, a double booking included. The difference is the agent that checks availability before booking: `Equals` fails it, because that is one more call.

## Run it

Python 3.12 or later. Tested with giskard-checks 1.1.0. It is not an agenteval dependency.

```bash
cd examples/giskard
pip install giskard-checks==1.1.0
python run_cases.py
```

The 12 cases are hand-written traces. They test the check, not a real agent. This is an independent example, not part of Giskard.
