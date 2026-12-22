"""Route OpenAI-compatible chat requests without a separate model call."""
from datetime import date
from email.utils import parsedate_to_datetime
import json
import logging
import math
import os
from threading import Lock
import time

from dotenv import load_dotenv
from openai import OpenAI
from openai.lib.streaming.chat import ChatCompletionStreamState

load_dotenv()
log = logging.getLogger(__name__)
ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
}
LONG_INPUT_CHARS = 12000  # Routing heuristic, independent of provider limits.
MAX_RETRY_WAIT = 20  # Keep an interactive chat from waiting minutes for quota.


_cooldowns = {}
_lock = Lock()


def retry_seconds(headers):
    """Accept delay seconds or an HTTP date. Use a short backoff if absent."""
    value = headers.get("retry-after", "")
    try:
        delay = float(value)
    except (ValueError, TypeError):
        try:
            delay = parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError, OSError, AttributeError):
            return 2
    return max(1, math.ceil(delay)) if math.isfinite(delay) else 2


def cooldown(provider, seconds=0):
    """Share the provider's wait across chat turns and tasks in this process."""
    key = (provider, os.getenv(provider.upper() + "_MODEL"))
    with _lock:
        now = time.monotonic()
        if seconds:
            _cooldowns[key] = max(_cooldowns.get(key, 0), now + seconds)
        return max(0, math.ceil(_cooldowns.get(key, 0) - now))


def configured(provider):
    return all(os.getenv(f"{provider.upper()}_{key}", "").strip()
               for key in ("API_KEY", "MODEL"))


def stream_chat(client, request, on_delta):
    """Forward text as it arrives and assemble a full completion for agent.run."""
    state = ChatCompletionStreamState(input_tools=request.get("tools", []))
    with client.chat.completions.create(
        **request, stream=True, stream_options={"include_usage": True}
    ) as chunks:
        for chunk in chunks:
            for choice in chunk.choices:
                # Gemini sometimes omits the index of a streamed function call.
                for index, call in enumerate(choice.delta.tool_calls or []):
                    if call.index is None:
                        call.index = index
            for event in state.handle_chunk(chunk):
                if event.type == "content.delta":
                    on_delta("delta", event.delta)
    return state.get_final_completion()


def runtime_messages(messages, provider, model):
    """Build fresh instructions for this attempt, including Auto failover."""
    identity = (
        f"Today is {date.today().isoformat()} (local date). You are MCP Agent. "
        f"This response uses provider {provider.title()} and model ID {model}. "
        "Only mention identity or today's date when asked. For identity questions use this "
        "exact provider and model ID regardless of past messages. No lookup needed for either."
    )
    history = list(messages)
    if history and history[0]["role"] == "system":
        identity += "\n" + history.pop(0)["content"]
    return [{"role": "system", "content": identity}, *history]


def chat(messages, tools=None, *, provider_mode="auto", on_delta=None, on_failure=None,
         history_provider=None, portable_history=None, **kw):
    """Return the completion and provider, with one delayed retry after 429s."""
    order = ["groq", "gemini"]
    if len(json.dumps(messages, ensure_ascii=False)) >= LONG_INPUT_CHARS:
        order.reverse()
    if provider_mode != "auto":
        if provider_mode not in ENDPOINTS:
            raise ValueError("Unknown provider")
        order = [provider_mode]
    pending = [p for p in order if configured(p)]
    if not pending:
        raise RuntimeError("Set a provider API key and model in .env")
    if tools:
        kw["tools"] = tools
    failures = []
    for attempt in range(2):
        limited = []
        for provider in pending:
            wait = cooldown(provider)
            if wait:
                failures.append(f"{provider} cooling down (retry in {wait}s)")
                limited.append(provider)
                continue
            prefix = provider.upper()
            try:
                with OpenAI(api_key=os.environ[prefix + "_API_KEY"],
                            base_url=ENDPOINTS[provider], timeout=40,
                            max_retries=0) as client:
                    model = os.environ[prefix + "_MODEL"]
                    # Tool-call metadata can be provider-specific. Use text evidence on a switch.
                    history = portable_history if portable_history and provider != history_provider else messages
                    request = dict(model=model, messages=runtime_messages(history, provider, model), **kw)
                    if on_delta is None:
                        response = client.chat.completions.create(**request)
                    else:
                        on_delta("provider", provider)
                        response = stream_chat(client, request, on_delta)
                if not response.choices:
                    raise ValueError("No completion")
                log.info("Answered by %s", provider)
                return response, provider
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                reason = f"{provider} {status or type(exc).__name__}"
                failures.append(reason)
                if on_failure:
                    on_failure(provider, status or type(exc).__name__)
                log.warning("Request failed (%s)", reason)
                if status == 429:
                    headers = getattr(getattr(exc, "response", None), "headers", {})
                    seconds = cooldown(provider, retry_seconds(headers))
                    failures[-1] += f" (retry in {seconds}s)"
                    limited.append(provider)
        if attempt or not limited:
            break
        delay = min(cooldown(provider) for provider in limited)
        if delay > MAX_RETRY_WAIT:
            break
        time.sleep(delay)
        pending = limited
    raise RuntimeError("Chat failed: " + ", ".join(failures))
