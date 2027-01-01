from agenteval.agent_client import _build_payload
from agenteval.models import ExpectedBehavior, TestCase, ToolCall, ToolDefinition
from agenteval.scoring.tool_accuracy import evaluate_tool_accuracy, score_tool_accuracy


def _call(name, **args):
    return ToolCall(name=name, arguments=args)


def _booking_expected(**extra):
    return ExpectedBehavior(
        tool="create_booking",
        params={"date": "2026-05-01", "time": "21:00", "guests": 4},
        **extra,
    )


def _booking_tool_flat():
    return ToolDefinition(
        name="create_booking",
        parameters={
            "date": {"type": "string"},
            "time": {"type": "string"},
            "guests": {"type": "integer"},
            "notes": {"type": "string"},
        },
    )


def test_correct_tool_and_params():
    expected = ExpectedBehavior(tool="get_weather", params={"city": "Madrid"})
    assert score_tool_accuracy(expected, [_call("get_weather", city="Madrid")]) == 100.0


def test_params_match_is_case_insensitive():
    expected = ExpectedBehavior(tool="get_weather", params={"city": "Madrid"})
    assert score_tool_accuracy(expected, [_call("get_weather", city=" madrid ")]) == 100.0


def test_correct_tool_wrong_params():
    expected = ExpectedBehavior(tool="get_weather", params={"city": "Madrid"})
    assert score_tool_accuracy(expected, [_call("get_weather", city="Paris")]) == 50.0


def test_wrong_tool():
    expected = ExpectedBehavior(tool="get_weather", params={"city": "Madrid"})
    assert score_tool_accuracy(expected, [_call("send_email", to="x")]) == 0.0


def test_no_tool_expected_and_none_called():
    expected = ExpectedBehavior(tool=None)
    assert score_tool_accuracy(expected, []) == 100.0


def test_no_tool_expected_but_one_called():
    expected = ExpectedBehavior(tool=None)
    assert score_tool_accuracy(expected, [_call("get_weather", city="Madrid")]) == 0.0


def test_expected_tool_but_none_called():
    expected = ExpectedBehavior(tool="get_weather", params={"city": "Madrid"})
    assert score_tool_accuracy(expected, []) == 0.0


def test_contains_matcher():
    expected = ExpectedBehavior(tool="get_weather", params={"city": {"contains": "madrid"}})
    assert score_tool_accuracy(expected, [_call("get_weather", city="Madrid, España")]) == 100.0
    assert score_tool_accuracy(expected, [_call("get_weather", city="Paris")]) == 50.0


def test_regex_matcher():
    expected = ExpectedBehavior(tool="get_weather", params={"city": {"regex": r"^mad\w+$"}})
    assert score_tool_accuracy(expected, [_call("get_weather", city="Madrid")]) == 100.0
    assert score_tool_accuracy(expected, [_call("get_weather", city="Valladolid")]) == 50.0


def test_invalid_regex_does_not_crash_the_run():
    # Una regex mal formada en la suite no debe propagar re.error: se trata como
    # "no coincide" (params incorrectos), no como un fallo del run.
    expected = ExpectedBehavior(tool="get_weather", params={"city": {"regex": "["}})
    assert score_tool_accuracy(expected, [_call("get_weather", city="Madrid")]) == 50.0


def test_plain_dict_value_still_uses_exact_equality():
    # Un dict esperado que no es un matcher reservado se compara por igualdad.
    expected = ExpectedBehavior(tool="t", params={"filters": {"country": "ES"}})
    assert score_tool_accuracy(expected, [_call("t", filters={"country": "ES"})]) == 100.0
    assert score_tool_accuracy(expected, [_call("t", filters={"country": "FR"})]) == 50.0


# --- Los cuatro casos problemáticos del agente de reservas ---


def test_duplicate_identical_tool_call_scores_zero():
    # 1. Reserva dos veces lo mismo.
    expected = _booking_expected()
    call = _call("create_booking", date="2026-05-01", time="21:00", guests=4)
    assert score_tool_accuracy(expected, [call, call]) == 0.0


def test_wrong_then_right_tool_call_scores_zero():
    # 2. Reserva con datos equivocados y luego con los buenos.
    expected = _booking_expected()
    wrong = _call("create_booking", date="2026-05-02", time="20:00", guests=2)
    right = _call("create_booking", date="2026-05-01", time="21:00", guests=4)
    assert score_tool_accuracy(expected, [wrong, right]) == 0.0


def test_expected_tool_plus_extra_unallowed_tool_scores_zero():
    # 3. Reserva bien y además llama a cancel_booking.
    expected = _booking_expected()
    booking = _call("create_booking", date="2026-05-01", time="21:00", guests=4)
    cancel = _call("cancel_booking", booking_id="123")
    assert score_tool_accuracy(expected, [booking, cancel]) == 0.0


def test_undeclared_argument_scores_wrong_params():
    # 4. Reserva bien pero añade un argumento no declarado en la tool (deposit=50).
    expected = _booking_expected()
    call = _call("create_booking", date="2026-05-01", time="21:00", guests=4, deposit=50)
    assert score_tool_accuracy(expected, [call], tools=[_booking_tool_flat()]) == 50.0


# --- allowed_tools ---


def test_allowed_tools_with_expected_tool_tolerates_multiple_auxiliary_calls():
    expected = _booking_expected(allowed_tools=["check_availability"])
    calls = [
        _call("check_availability", date="2026-05-01"),
        _call("check_availability", date="2026-05-01", time="21:00"),
        _call("create_booking", date="2026-05-01", time="21:00", guests=4),
    ]
    assert score_tool_accuracy(expected, calls, tools=[_booking_tool_flat()]) == 100.0


def test_allowed_tools_does_not_excuse_missing_expected_tool():
    expected = _booking_expected(allowed_tools=["check_availability"])
    calls = [_call("check_availability", date="2026-05-01")]
    score, reason = evaluate_tool_accuracy(expected, calls)
    assert score == 0.0
    assert "create_booking" in reason


def test_allowed_tools_never_tolerates_repeating_expected_tool():
    expected = _booking_expected(allowed_tools=["create_booking", "check_availability"])
    call = _call("create_booking", date="2026-05-01", time="21:00", guests=4)
    score, reason = evaluate_tool_accuracy(expected, [call, call])
    assert score == 0.0
    assert "2 veces" in reason


def test_allowed_tools_with_tool_none():
    expected = ExpectedBehavior(tool=None, allowed_tools=["check_availability"])
    assert score_tool_accuracy(expected, []) == 100.0
    assert (
        score_tool_accuracy(
            expected,
            [
                _call("check_availability", date="2026-05-01"),
                _call("check_availability", date="2026-05-02"),
            ],
        )
        == 100.0
    )
    score, reason = evaluate_tool_accuracy(
        expected,
        [
            _call("check_availability", date="2026-05-01"),
            _call("create_booking", date="2026-05-01", time="21:00", guests=4),
        ],
    )
    assert score == 0.0
    assert "create_booking" in reason


# --- Formatos de ToolDefinition.parameters y parámetros opcionales ---


def test_declared_optional_param_not_in_expected_is_not_penalized():
    expected = _booking_expected()
    call = _call("create_booking", date="2026-05-01", time="21:00", guests=4, notes="mesa ventana")
    assert score_tool_accuracy(expected, [call], tools=[_booking_tool_flat()]) == 100.0


def test_json_schema_parameters_format_checks_undeclared_and_optional():
    json_schema_tool = ToolDefinition(
        name="create_booking",
        parameters={
            "type": "object",
            "properties": {
                "date": {"type": "string"},
                "time": {"type": "string"},
                "guests": {"type": "integer"},
                "notes": {"type": "string"},
            },
            "required": ["date", "time", "guests"],
        },
    )
    expected = _booking_expected()

    valid_with_optional = _call(
        "create_booking", date="2026-05-01", time="21:00", guests=4, notes="terraza"
    )
    assert score_tool_accuracy(expected, [valid_with_optional], tools=[json_schema_tool]) == 100.0

    with_undeclared = _call("create_booking", date="2026-05-01", time="21:00", guests=4, deposit=50)
    score, reason = evaluate_tool_accuracy(expected, [with_undeclared], tools=[json_schema_tool])
    assert score == 50.0
    assert "deposit" in reason


def test_json_schema_properties_without_type_object():
    tool = ToolDefinition(
        name="create_booking",
        parameters={
            "properties": {
                "date": {"type": "string"},
                "time": {"type": "string"},
                "guests": {"type": "integer"},
            }
        },
    )
    expected = _booking_expected()
    with_undeclared = _call("create_booking", date="2026-05-01", time="21:00", guests=4, deposit=50)
    assert score_tool_accuracy(expected, [with_undeclared], tools=[tool]) == 50.0


def test_no_declared_parameters_or_missing_definition_does_not_penalize():
    expected = _booking_expected()
    call = _call("create_booking", date="2026-05-01", time="21:00", guests=4, deposit=50)
    # Sin tools (firma clásica de 2 argumentos)
    assert score_tool_accuracy(expected, [call]) == 100.0
    # Definición sin parameters
    empty_def = ToolDefinition(name="create_booking")
    assert score_tool_accuracy(expected, [call], tools=[empty_def]) == 100.0
    # Definición de otra tool
    other_def = ToolDefinition(name="other", parameters={"x": {"type": "string"}})
    assert score_tool_accuracy(expected, [call], tools=[other_def]) == 100.0


def test_build_payload_supports_flat_and_json_schema_parameters():
    flat_case = TestCase(name="flat", input="hola", tools=[_booking_tool_flat()])
    flat_params = _build_payload(flat_case)["tools"][0]["function"]["parameters"]
    assert flat_params["type"] == "object"
    assert "date" in flat_params["properties"]

    schema_tool = ToolDefinition(
        name="create_booking",
        parameters={
            "type": "object",
            "properties": {"date": {"type": "string"}},
            "required": ["date"],
        },
    )
    schema_case = TestCase(name="schema", input="hola", tools=[schema_tool])
    schema_params = _build_payload(schema_case)["tools"][0]["function"]["parameters"]
    assert schema_params == {
        "type": "object",
        "properties": {"date": {"type": "string"}},
        "required": ["date"],
    }
