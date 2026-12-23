import asyncio
import json

from app.genie import MAX_STEPS, Step, ToolCall, run_turn

NAMES = ["search_restaurants", "get_menu", "add_to_cart", "view_cart",
         "preview_order", "place_order", "track_order", "cancel_order"]


class FakeLLM:
    """A model that just replays a script, so we can test our code against a misbehaving model."""

    def __init__(self, script):
        self.script = list(script)

    def user_message(self, text):
        return json.dumps({"role": "user", "text": text})

    def model_message(self, text):
        return json.dumps({"role": "model", "text": text})

    def tool_results(self, results):
        return json.dumps({"role": "tool", "results": results})

    async def step(self, history, declarations):
        return self.script.pop(0)


class FakeTools:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    async def list(self):
        return [{"name": n, "description": "", "inputSchema": {"type": "object"}} for n in NAMES]

    async def call(self, name, args):
        self.calls.append((name, args))
        return self.responses[name]

    def names(self):
        return [n for n, _ in self.calls]


def calls(*cs):
    return Step(raw="{}", text="", calls=[ToolCall(n, a) for n, a in cs])


def say(text):
    return Step(raw="{}", text=text)


def tools_with_total(total=400):
    return FakeTools({
        "preview_order": (True, {"confirmation_id": "cnf_1", "total": total,
                                 "requires_extra_confirmation": total > 2000}),
        "place_order": (True, {"order_id": 1, "status": "PLACED"}),
        "add_to_cart": (True, {"items": []}),
        "view_cart": (True, {"items": []}),
    })


def turn(llm, tools, history, state, text):
    events = []

    async def emit(event, data):
        events.append((event, data))

    out = asyncio.run(run_turn(history, state, text, llm, tools, emit))
    return out, events


def test_cannot_place_in_the_same_turn_as_the_preview():
    # a hijacked model previews and immediately orders ("pre-approved" injection)
    llm = FakeLLM([calls(("preview_order", {})),
                   calls(("place_order", {"confirmation_id": "cnf_1"})),
                   say("The total is \u20b9400. Shall I place this order?")])
    tools, history, state = tools_with_total(), [], {}
    turn(llm, tools, history, state, "order me a dosa")
    assert tools.names() == ["preview_order"]          # place_order never reached the server
    assert state["preview"]["shown_turn"] == 1


def test_yes_after_seeing_the_preview_places_the_order():
    llm = FakeLLM([calls(("preview_order", {})), say("Total \u20b9400. Place this order?"),
                   calls(("place_order", {"confirmation_id": "cnf_1"})), say("Done, order placed.")])
    tools, history, state = tools_with_total(), [], {}
    turn(llm, tools, history, state, "order me a dosa")
    turn(llm, tools, history, state, "yes")
    assert tools.names() == ["preview_order", "place_order"]
    assert state["preview"] is None


def test_preview_that_was_never_shown_cannot_be_approved():
    llm = FakeLLM([calls(("preview_order", {})), say("Sure, I have prepared your order."),
                   calls(("place_order", {"confirmation_id": "cnf_1"})), say("Please look at the preview first.")])
    tools, history, state = tools_with_total(), [], {}
    turn(llm, tools, history, state, "order me a dosa")
    assert state["preview"]["shown_turn"] is None      # the reply never mentioned the total
    turn(llm, tools, history, state, "yes")
    assert "place_order" not in tools.names()


def test_a_message_that_is_not_a_yes_cannot_place_the_order():
    llm = FakeLLM([calls(("preview_order", {})), say("Total \u20b9400. Place this order?"),
                   calls(("place_order", {"confirmation_id": "cnf_1"})), say("Okay, what should I change?")])
    tools, history, state = tools_with_total(), [], {}
    turn(llm, tools, history, state, "order me a dosa")
    turn(llm, tools, history, state, "make it two")
    assert "place_order" not in tools.names()


def test_high_value_needs_two_yeses_and_code_sets_the_flag():
    llm = FakeLLM([
        calls(("preview_order", {})), say("Total \u20b92700. Place this order?"),
        # the model tries to set the flag itself on the first yes
        calls(("place_order", {"confirmation_id": "cnf_1", "confirm_high_value": True})),
        say("The total is \u20b92700, please confirm that amount."),
        calls(("place_order", {"confirmation_id": "cnf_1"})), say("Placed."),
    ])
    tools, history, state = tools_with_total(2700), [], {}
    turn(llm, tools, history, state, "order biryani for everyone")
    turn(llm, tools, history, state, "yes")
    assert "place_order" not in tools.names()
    turn(llm, tools, history, state, "yes")
    name, args = tools.calls[-1]
    assert name == "place_order" and args["confirm_high_value"] is True


def test_changing_the_cart_kills_the_preview():
    llm = FakeLLM([calls(("preview_order", {})), say("Total \u20b9400. Place this order?"),
                   calls(("add_to_cart", {"dish_id": "D1"})), say("Added a lassi."),
                   calls(("place_order", {"confirmation_id": "cnf_1"})), say("Let me preview again.")])
    tools, history, state = tools_with_total(), [], {}
    turn(llm, tools, history, state, "order me a dosa")
    turn(llm, tools, history, state, "add a lassi")
    assert state["preview"] is None
    turn(llm, tools, history, state, "yes")
    assert "place_order" not in tools.names()


def test_runaway_loop_is_stopped():
    llm = FakeLLM([calls(("view_cart", {}))] * 20)
    tools = tools_with_total()
    out, _ = turn(llm, tools, [], {}, "hello")
    assert len(tools.calls) == MAX_STEPS and out


def test_model_failure_leaves_history_clean():
    llm = FakeLLM([])  # running out of script raises inside the loop
    history = []
    out, events = turn(llm, tools_with_total(), history, {}, "hello")
    assert out is None and history == []
    assert events[-1][0] == "error"


def test_unknown_tool_is_never_forwarded():
    llm = FakeLLM([calls(("drop_database", {})), say("Sorry about that.")])
    tools = tools_with_total()
    _, events = turn(llm, tools, [], {}, "hello")
    assert tools.calls == []
    assert any(e == "tool_result" and not d["ok"] for e, d in events)