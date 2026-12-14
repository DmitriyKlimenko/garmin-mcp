"""Tool usage journal.

The server writes one line per tool call to ~/Library/Logs/garmin-mcp/usage.log:
time, tool, arguments (dates, types, ids), how long it took and how big the
answer was. No Garmin data goes into the log, only its size.

See the summary with:

    uv run garmin-usage
"""

import json
import logging
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

# Not next to the code: when the server runs straight from GitHub (uvx), the code lives
# in uv's cache, which can be wiped at any time. ~/Library/Logs is where macOS apps keep logs.
LOG_FILE = Path("~/Library/Logs/garmin-mcp/usage.log").expanduser()

# Rough token estimate. Plain text is ~4 characters per token; our answers are JSON
# full of numbers, braces and quotes, which split into more tokens: ~3 chars/token.
CHARS_PER_TOKEN = 3

log = logging.getLogger("garmin-mcp")


def _answer_chars(result: Any) -> tuple[int, bool]:
    """Length of the text Claude receives, and whether the call was an error."""
    if hasattr(result, "model_dump"):
        result = result.model_dump(mode="json")
    if not isinstance(result, dict):
        return 0, False
    chars = sum(len(c.get("text", "")) for c in result.get("content") or [] if isinstance(c, dict))
    return chars, bool(result.get("isError") or result.get("is_error"))


async def usage_middleware(ctx: Any, call_next: Any) -> Any:
    """Runs around every request to the server; records only tools/call."""
    if getattr(ctx, "method", None) != "tools/call":
        return await call_next(ctx)

    started = time.monotonic()
    result = await call_next(ctx)
    try:
        params = ctx.params if isinstance(ctx.params, dict) else {}
        chars, is_error = _answer_chars(result)
        entry = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "tool": params.get("name"),
            "args": params.get("arguments") or {},
            "seconds": round(time.monotonic() - started, 2),
            "chars": chars,
            "tokens": chars // CHARS_PER_TOKEN,
            "error": is_error,
        }
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        # The journal must never break a tool call.
        log.exception("Could not write usage log")
    return result


def summary() -> None:
    """Print usage per tool: calls, average and largest answer in tokens, and unused tools."""
    from .server import mcp  # imported here so the summary does not start a server

    all_tools = sorted(t.name for t in mcp._tool_manager.list_tools())
    stats: dict[str, list[int]] = defaultdict(list)
    first = last = None
    if LOG_FILE.exists():
        for line in LOG_FILE.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            stats[e["tool"]].append(e.get("tokens", 0))
            first = first or e["time"]
            last = e["time"]

    if not stats:
        print(f"No tool calls recorded yet ({LOG_FILE}).")
    else:
        print(f"Tool calls from {first} to {last}\n")
        print(f"{'tool':28} {'calls':>5} {'avg tokens':>11} {'max tokens':>11} {'total tokens':>13}")
        rows = sorted(stats.items(), key=lambda kv: -sum(kv[1]))
        for name, tokens in rows:
            print(f"{name:28} {len(tokens):>5} {sum(tokens) // len(tokens):>11} {max(tokens):>11} {sum(tokens):>13}")
        print(f"\nAll calls: {sum(len(t) for t in stats.values())}, ~{sum(sum(t) for t in stats.values())} tokens of answers")

    unused = [t for t in all_tools if t not in stats]
    print(f"\nNever used ({len(unused)} of {len(all_tools)}): {', '.join(unused) or 'none'}")
