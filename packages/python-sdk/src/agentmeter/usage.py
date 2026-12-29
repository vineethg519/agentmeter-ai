"""Explicit adapters for text-only OpenAI token accounting."""
from collections.abc import Mapping


def _get(obj, key):
    return obj.get(key) if isinstance(obj, Mapping) else getattr(obj, key, None)


def count(value):
    return value if type(value) is int and 0 <= value <= 2**63 - 1 else None


def normalize_usage(usage, *, provider="openai", api="responses"):
    """Return only three normalized counts; never infer missing counts as zero.

    Unsupported providers/API formats and known audio usage remain unpriced.
    Caller must ensure the model's billing fits text-only inclusive input semantics.
    """
    unknown = dict(input_tokens=None, output_tokens=None, cached_input_tokens=None)
    try:
        if provider != "openai" or api not in {"responses", "chat_completions"}:
            return unknown
        if api == "responses":
            i, o = "input_tokens", "output_tokens"
            details, output_details = "input_tokens_details", "output_tokens_details"
        else:
            i, o = "prompt_tokens", "completion_tokens"
            details, output_details = "prompt_tokens_details", "completion_tokens_details"
        if any(_get(_get(usage, key), "audio_tokens") not in (None, 0)
               for key in (details, output_details)):
            return unknown
        total = count(_get(usage, i))
        output = count(_get(usage, o))
        cached = count(_get(_get(usage, details), "cached_tokens"))
        if total is not None and cached is not None and cached > total:
            return unknown
        return dict(input_tokens=total, output_tokens=output, cached_input_tokens=cached)
    except Exception:
        return unknown
