def test_stored_model_reply_keeps_thought_signature():
    from google.genai import types
    original = types.Content(role="model", parts=[types.Part(
        function_call=types.FunctionCall(name="view_cart", args={"a": 1}),
        thought_signature=b"\x00\xffabc")])
    back = types.Content.model_validate_json(original.model_dump_json(exclude_none=True))
    assert back.parts[0].thought_signature == b"\x00\xffabc"
    assert back.parts[0].function_call.name == "view_cart"