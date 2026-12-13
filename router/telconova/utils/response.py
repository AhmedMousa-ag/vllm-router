"""Helpers about the model's answer: output masking and turning it into chat-log messages."""

import telconova_core as core

from telconova.configs.settings import TEXT_FIELDS


def mask_attrs(obj, names: tuple[str, ...], counts: dict) -> None:
    for name in names:
        if isinstance(value := getattr(obj, name, None), str):
            setattr(obj, name, core.redact_tree(value, counts))


# TODO move it to rust side.
def mask_stream(chunks: list, counts: dict) -> None:
    """Masks a complete stream in place. A value can span chunks, so each field is joined
    first; if something was masked, the whole text moves to the field's first chunk."""
    parts: dict[tuple, list] = {}
    for chunk in chunks:
        for choice in getattr(chunk, "choices", None) or []:
            delta = getattr(choice, "delta", None)
            for obj in (choice, delta):
                for name in TEXT_FIELDS:
                    if isinstance(getattr(obj, name, None), str):
                        parts.setdefault((choice.index, name), []).append((obj, name))
            for call in getattr(delta, "tool_calls", None) or []:
                if isinstance(getattr(call.function, "arguments", None), str):
                    parts.setdefault((choice.index, "tool", call.index), []).append(
                        (call.function, "arguments")
                    )
    for fields in parts.values():
        text = "".join(getattr(obj, name) for obj, name in fields)
        masked = core.redact_tree(text, counts)
        if masked != text:
            for i, (obj, name) in enumerate(fields):
                setattr(obj, name, masked if i == 0 else "")


def stream_answer(chunks: list) -> dict:
    """The assistant message a (masked) stream adds up to."""
    text, calls = [], {}
    for chunk in chunks:
        for choice in getattr(chunk, "choices", None) or []:
            delta = getattr(choice, "delta", None)
            if isinstance(getattr(delta, "content", None), str):
                text.append(delta.content)
            for call in getattr(delta, "tool_calls", None) or []:
                entry = calls.setdefault(call.index, {"name": "", "arguments": ""})
                entry["name"] += getattr(call.function, "name", None) or ""
                entry["arguments"] += getattr(call.function, "arguments", None) or ""
    return {
        "role": "assistant",
        "content": "".join(text) or None,
        "tool_calls": [{"type": "function", "function": f} for f in calls.values()]
        or None,
    }


def answer(response) -> list:
    return [
        m.model_dump(exclude_none=True) if hasattr(m, "model_dump") else m
        for m in (
            getattr(c, "message", None)
            for c in getattr(response, "choices", None) or []
        )
    ]
