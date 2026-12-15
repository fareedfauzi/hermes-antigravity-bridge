"""agy-direct: a Discord-only ``/agy <prompt>`` bridge to the Google Antigravity CLI (``agy``).

Unofficial, experimental proof of concept. It is not affiliated with Google or Nous Research.

The plugin runs ``agy`` as a subprocess (``asyncio.create_subprocess_exec``, never a shell), reads its
``--output-format stream-json`` events, shows a throttled live progress message, and posts the final
answer as Discord-sized Markdown chunks.

Only the standard library is used, so the pure helpers can be unit tested without Hermes installed.
Hermes-specific calls are limited to ``ctx.get_config``, ``ctx.register_command`` and
``ctx.apost_message`` / ``handle.aedit``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

logger = logging.getLogger("agy_direct")

PLUGIN_NAME = "agy-direct"
PLATFORM_NAME = "discord"

# Defaults; every value can be overridden under plugins.entries.agy-direct.settings in config.yaml.
DEFAULTS: dict[str, Any] = {
    "binary": "auto",                # "auto" resolves `agy` on PATH
    "workspace": "",                 # working directory for agy; empty = the Hermes session cwd
    "timeout_seconds": 135,          # hard wall-clock limit enforced by this plugin
    "cli_print_timeout_seconds": 120,  # passed to agy as --print-timeout
    "max_concurrent": 2,
    "max_prompt_chars": 4000,
    "skip_permissions": False,       # True adds --dangerously-skip-permissions (see SECURITY.md)
    "model": "",                     # optional; passed as --model only when set
    "allowed_user_ids": [],          # Discord user IDs (strings). Empty list = nobody allowed.
    "show_progress": True,
    "progress_interval_seconds": 1.5,
    "show_footer": True,
}

CHUNK_TARGET = 1700          # Discord hard limit is 2000; leave room for part headers and footers
PART_HEADER_RESERVE = 24     # "**Part 12/12**\n" budget
FOOTER_RESERVE = 120         # footer budget on the last chunk
MAX_PROGRESS_ENTRIES = 12
PROGRESS_CHAR_BUDGET = 1800

DISCORD_FORMAT_INSTRUCTIONS = """

---
Formatting rules for this reply (it will be shown in a Discord message):
- Use standard Markdown only. Discord does not render tables or HTML, so use lists or code blocks instead.
- Put code in fenced code blocks with a language tag. Keep indentation inside code blocks.
- Use headings no larger than '###'.
- Do not mention, ping, or tag users, roles, or @everyone/@here.
- Be concise. Long output is split into several Discord messages automatically.
"""

# Friendly labels for the tool names that agy reports in step_update events.
TOOL_LABELS: dict[str, str] = {
    "read_file": "Reading a file",
    "view_file": "Viewing a file",
    "list_dir": "Listing a directory",
    "find_by_name": "Finding files",
    "grep_search": "Searching code",
    "write_to_file": "Writing a file",
    "replace_file_content": "Editing a file",
    "multi_replace_file_content": "Editing files",
    "sed_file": "Editing a file",
    "run_command": "Running a command",
    "command_status": "Checking a command",
    "send_command_input": "Sending command input",
    "search_web": "Searching the web",
    "read_url_content": "Reading a web page",
    "open_browser_url": "Opening a browser page",
    "generate_image": "Generating an image",
    "invoke_subagent": "Running a subagent",
    "ask_question": "Asking a question",
    "ask_permission": "Waiting for permission",
}

_SAFE_TOOL_NAME = re.compile(r"[^a-z0-9_]")


def tool_label(tool_name: str) -> str:
    """Friendly label for an agy tool name. Unknown names are reduced to [a-z0-9_] and shown as-is."""
    key = str(tool_name or "").strip().lower()
    if key in TOOL_LABELS:
        return TOOL_LABELS[key]
    cleaned = _SAFE_TOOL_NAME.sub("", key)[:40]
    return f"Using tool: {cleaned}" if cleaned else "Using a tool"


# ---------------------------------------------------------------------------
# Stream parsing
# ---------------------------------------------------------------------------

@dataclass
class StreamState:
    """What the bridge knows about one agy run, built from stream-json events."""

    conversation_id: str = ""
    status: str = ""                 # from the final result event: SUCCESS, ... (other values = failure)
    response: str = ""               # final result text, if the result event carried one
    text_parts: list[str] = field(default_factory=list)   # streamed agent_response text_delta values
    activity: list[str] = field(default_factory=list)     # friendly tool labels, in order, deduplicated
    error: str = ""
    finished: bool = False
    ignored_lines: int = 0

    @property
    def final_text(self) -> str:
        """Final answer: the result event's response when present, else the streamed deltas."""
        if self.response.strip():
            return self.response
        return "".join(self.text_parts)


class StreamParser:
    """Parses agy ``--output-format stream-json`` NDJSON. Unknown or malformed lines are counted and skipped."""

    def __init__(self) -> None:
        self.state = StreamState()

    def feed_line(self, line: str | bytes) -> bool:
        """Consume one line. Returns True when the line changed visible state (e.g. new activity)."""
        if isinstance(line, bytes):
            line = line.decode("utf-8", errors="replace")
        line = line.strip()
        if not line:
            return False
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            self.state.ignored_lines += 1
            return False
        if not isinstance(event, dict):
            self.state.ignored_lines += 1
            return False
        kind = event.get("event")
        if kind == "init":
            return self._on_init(event.get("init") or {}, event)
        if kind == "step_update":
            return self._on_step(event.get("step_update") or {})
        if kind == "result":
            return self._on_result(event.get("result") or {})
        self.state.ignored_lines += 1
        return False

    def _on_init(self, init: dict, event: dict) -> bool:
        conv = event.get("conversation_id") or init.get("conversation_id") or ""
        if conv:
            self.state.conversation_id = str(conv)
        return False

    def _on_step(self, step: dict) -> bool:
        conv = step.get("conversation_id")
        if conv and not self.state.conversation_id:
            self.state.conversation_id = str(conv)
        step_type = step.get("step_type")
        if step_type == "tool" and step.get("state") == "ACTIVE":
            label = tool_label(step.get("tool_name", ""))
            if label not in self.state.activity:
                self.state.activity.append(label)
                return True
            return False
        if step_type == "agent_response":
            delta = step.get("text_delta")
            if isinstance(delta, str) and delta:
                self.state.text_parts.append(delta)
            return False
        return False

    def _on_result(self, result: dict) -> bool:
        self.state.finished = True
        self.state.status = str(result.get("status") or "")
        conv = result.get("conversation_id")
        if conv:
            self.state.conversation_id = str(conv)
        resp = result.get("response")
        if isinstance(resp, str):
            self.state.response = resp
        if self.state.status and self.state.status != "SUCCESS":
            self.state.error = f"agy finished with status {self.state.status}"
        return True


# ---------------------------------------------------------------------------
# Text helpers: validation, mention neutralising, progress, chunking
# ---------------------------------------------------------------------------

class PromptError(ValueError):
    """Raised for a prompt that must not be sent to agy."""


def validate_prompt(raw: Optional[str], max_chars: int = DEFAULTS["max_prompt_chars"]) -> str:
    """Return the cleaned prompt, or raise PromptError. Rejects empty input, NUL bytes and oversize input."""
    if raw is None:
        raise PromptError("Usage: /agy <prompt>")
    text = str(raw).strip()
    if not text:
        raise PromptError("Usage: /agy <prompt>")
    if "\x00" in text:
        raise PromptError("The prompt contains a NUL byte and was not sent.")
    if len(text) > max_chars:
        raise PromptError(f"The prompt is {len(text)} characters; the limit is {max_chars}.")
    return text


_ZWSP = "\u200b"  # zero-width space: breaks the mention token without changing how the text reads
_MENTION_PATTERNS = [
    (re.compile(r"@(everyone|here)\b"), lambda m: "@" + _ZWSP + m.group(1)),
    (re.compile(r"<@(!?|&)(\d+)>"), lambda m: "<@" + m.group(1) + _ZWSP + m.group(2) + ">"),
]


def sanitize_mentions(text: str) -> str:
    """Stop Discord mentions from pinging: @everyone, @here, <@id>, <@&id>. Text is otherwise unchanged."""
    out = text
    for pattern, repl in _MENTION_PATTERNS:
        out = pattern.sub(repl, out)
    return out


def _fence_info(line: str) -> Optional[str]:
    """If *line* opens or closes a fenced code block, return the stripped fence text; else None."""
    stripped = line.lstrip()
    if stripped.startswith("```"):
        return stripped
    return None


def chunk_markdown(text: str, limit: int = CHUNK_TARGET) -> list[str]:
    """Split Markdown into chunks of at most *limit* characters without losing indentation.

    Rules:
    - Lines are kept verbatim. Leading spaces are never stripped (this is the bug in Hermes'
      base_chunking, which strips the start of the remainder after each split).
    - Splits happen at line boundaries. A line longer than the budget is split by characters.
    - If a split happens inside a fenced code block, the chunk is closed with ``` and the next
      chunk reopens the same fence line, so each message renders correctly on its own.
    """
    if limit < 80:
        raise ValueError("limit too small for fenced chunking")
    src = (text or "").replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
    if not src:
        return []

    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    open_fence: Optional[str] = None  # fence line that is currently open, if any

    def budget() -> int:
        # Reserve room for the closing fence that a split inside a code block needs.
        return limit - (4 if open_fence is not None else 0)

    def flush() -> None:
        nonlocal cur, cur_len
        body = list(cur)
        if open_fence is not None:
            body.append("```")
        chunks.append("\n".join(body))
        cur = [open_fence] if open_fence is not None else []
        cur_len = len(open_fence) + 1 if open_fence is not None else 0

    for raw_line in src.split("\n"):
        # A line longer than an empty chunk can hold is split by characters (indentation kept).
        overhead = (len(open_fence) + 1 if open_fence is not None else 0) + 4
        pieces = [raw_line]
        if len(raw_line) + 1 > limit - overhead:
            width = limit - overhead - 1
            pieces = [raw_line[i:i + width] for i in range(0, len(raw_line), width)]

        for piece in pieces:
            add = len(piece) + 1
            if cur and cur_len + add > budget():
                flush()
            cur.append(piece)
            cur_len += add
            fence = _fence_info(piece)
            if fence is not None:
                # Opening fence sets the state; a bare closing fence clears it.
                if open_fence is None:
                    open_fence = fence
                elif fence == "```" or fence.strip("`") == "":
                    open_fence = None
    if cur and any(line.strip() for line in cur):
        body = list(cur)
        if open_fence is not None:
            body.append("```")
        chunks.append("\n".join(body))
    return chunks


def format_parts(text: str, footer: str = "", limit: int = CHUNK_TARGET) -> list[str]:
    """Chunk *text* for Discord, add ``**Part i/n**`` headers when there is more than one part,
    and append *footer* to the last part only."""
    body_chunks = chunk_markdown(text, limit=limit - PART_HEADER_RESERVE - (FOOTER_RESERVE if footer else 0))
    if not body_chunks:
        body_chunks = ["_(empty response)_"]
    total = len(body_chunks)
    parts: list[str] = []
    for index, body in enumerate(body_chunks, start=1):
        body = sanitize_mentions(body)
        if total > 1:
            body = f"**Part {index}/{total}**\n{body}"
        if footer and index == total:
            body = f"{body}\n{footer}"
        parts.append(body)
    return parts


def render_progress(activity: Iterable[str], elapsed_seconds: float, *, done: bool = False) -> str:
    """Progress message text: header, elapsed time, and the most recent activity entries.
    Output always stays under PROGRESS_CHAR_BUDGET characters."""
    entries = list(activity)
    hidden = max(0, len(entries) - MAX_PROGRESS_ENTRIES)
    shown = entries[-MAX_PROGRESS_ENTRIES:]
    header = "**Antigravity finished**" if done else "**Antigravity is working**"
    lines = [f"{header} · {elapsed_seconds:.0f}s"]
    if hidden:
        lines.append(f"… {hidden} earlier steps")
    for label in shown:
        lines.append(f"• {label}")
    if not shown and not done:
        lines.append("• Starting")
    text = sanitize_mentions("\n".join(lines))
    if len(text) > PROGRESS_CHAR_BUDGET:
        text = text[: PROGRESS_CHAR_BUDGET - 1] + "…"
    return text


# ---------------------------------------------------------------------------
# Access control and configuration
# ---------------------------------------------------------------------------

def _platform_value(platform: Any) -> str:
    value = getattr(platform, "value", platform)
    return str(value or "").strip().lower()


def is_authorized(source: Any, allowed_user_ids: Iterable[Any]) -> tuple[bool, str]:
    """Fail-closed check on a Hermes SessionSource. Returns (allowed, reason).

    Denies when: the source is missing, the platform is not Discord, the author is a bot or webhook,
    the user id is missing, or the allowlist is empty or does not contain the user.
    """
    if source is None:
        return False, "no session source"
    if _platform_value(getattr(source, "platform", None)) != PLATFORM_NAME:
        return False, "not a Discord session"
    if bool(getattr(source, "is_bot", False)):
        return False, "bot or webhook author"
    user_id = getattr(source, "user_id", None)
    if user_id is None or str(user_id).strip() == "":
        return False, "missing user id"
    allowed = {str(v).strip() for v in allowed_user_ids if str(v).strip()}
    if not allowed:
        return False, "allowlist is empty"
    if str(user_id).strip() not in allowed:
        return False, "user not in allowlist"
    return True, "ok"


def resolve_settings(get: Callable[[str, Any], Any]) -> dict[str, Any]:
    """Merge defaults with plugin settings from *get* (a ctx.get_config-like callable).
    Bad values fall back to the default instead of raising."""
    out: dict[str, Any] = {}
    for key, default in DEFAULTS.items():
        try:
            value = get(key, default)
        except Exception:  # pragma: no cover - defensive; config reads should not break the command
            value = default
        out[key] = default if value is None else value
    out["allowed_user_ids"] = [str(v).strip() for v in (out["allowed_user_ids"] or []) if str(v).strip()]
    for key in ("timeout_seconds", "cli_print_timeout_seconds", "max_concurrent", "max_prompt_chars"):
        try:
            out[key] = int(out[key])
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    try:
        out["progress_interval_seconds"] = max(0.5, float(out["progress_interval_seconds"]))
    except (TypeError, ValueError):
        out["progress_interval_seconds"] = DEFAULTS["progress_interval_seconds"]
    out["max_concurrent"] = max(1, out["max_concurrent"])
    out["timeout_seconds"] = max(10, min(out["timeout_seconds"], 600))
    out["cli_print_timeout_seconds"] = max(10, min(out["cli_print_timeout_seconds"], out["timeout_seconds"] - 5))
    out["skip_permissions"] = out["skip_permissions"] is True
    out["show_progress"] = out["show_progress"] is not False
    out["show_footer"] = out["show_footer"] is not False
    return out


_ENV_ALLOWLIST = (
    "PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TMPDIR",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS",
)


def build_env(environ: Optional[dict[str, str]] = None) -> dict[str, str]:
    """Environment for the agy child: a small allowlist only. Hermes secrets such as the Discord
    bot token and model provider keys are never passed on."""
    src = os.environ if environ is None else environ
    return {k: src[k] for k in _ENV_ALLOWLIST if k in src}


def resolve_binary(setting: str, which: Callable[[str], Optional[str]] = None) -> Optional[str]:
    """``auto`` finds agy on PATH; any other value is used as given (absolute path recommended)."""
    if setting and setting != "auto":
        return setting
    import shutil
    finder = which or shutil.which
    return finder("agy")


def build_argv(binary: str, prompt: str, settings: dict[str, Any]) -> list[str]:
    """argv for one agy print-mode run. Uses exec-style arguments only; the prompt is never shell-parsed.
    ``--prompt=`` keeps a prompt that starts with '-' from being read as a flag."""
    argv = [
        binary,
        f"--prompt={prompt}",
        "--output-format", "stream-json",
        "--print-timeout", f"{int(settings['cli_print_timeout_seconds'])}s",
        "--disable-slash-commands",
    ]
    if settings.get("model"):
        argv += ["--model", str(settings["model"])]
    if settings.get("skip_permissions"):
        argv.append("--dangerously-skip-permissions")
    return argv


# ---------------------------------------------------------------------------
# Concurrency
# ---------------------------------------------------------------------------

_active_runs = 0


def try_acquire(limit: int) -> bool:
    """Non-blocking slot acquire. Returns False when *limit* runs are already active."""
    global _active_runs
    if _active_runs >= limit:
        return False
    _active_runs += 1
    return True


def release() -> None:
    global _active_runs
    _active_runs = max(0, _active_runs - 1)


def active_runs() -> int:
    return _active_runs


# ---------------------------------------------------------------------------
# Subprocess runner
# ---------------------------------------------------------------------------

_STDERR_CAP = 64 * 1024
_STDOUT_LINE_LIMIT = 4 * 1024 * 1024


async def _drain_stderr(stream: Optional[asyncio.StreamReader], sink: bytearray) -> None:
    if stream is None:
        return
    while True:
        chunk = await stream.read(4096)
        if not chunk:
            return
        if len(sink) < _STDERR_CAP:
            sink.extend(chunk[: _STDERR_CAP - len(sink)])


async def run_agy(
    argv: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    timeout_seconds: float,
    on_event: Optional[Callable[[StreamState, bool], Any]] = None,
    clock: Callable[[], float] = time.monotonic,
) -> StreamState:
    """Run agy, feed each stdout line to a StreamParser, and call ``on_event(state, changed)`` after
    every line (await it when it is a coroutine). Raises asyncio.TimeoutError after *timeout_seconds*
    and kills the child. Raises OSError (e.g. FileNotFoundError) if the binary cannot start."""
    parser = StreamParser()
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=env,
        limit=_STDOUT_LINE_LIMIT,
    )
    stderr_buf = bytearray()
    stderr_task = asyncio.ensure_future(_drain_stderr(proc.stderr, stderr_buf))
    deadline = clock() + timeout_seconds

    async def pump() -> None:
        assert proc.stdout is not None
        while True:
            remaining = deadline - clock()
            if remaining <= 0:
                raise asyncio.TimeoutError()
            line = await asyncio.wait_for(proc.stdout.readline(), timeout=remaining)
            if not line:
                return
            changed = parser.feed_line(line)
            if on_event is not None:
                ret = on_event(parser.state, changed)
                if asyncio.iscoroutine(ret):
                    await ret

    try:
        await pump()
        await asyncio.wait_for(proc.wait(), timeout=max(1.0, deadline - clock()))
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        parser.state.error = "timed out"
        raise
    finally:
        await asyncio.gather(stderr_task, return_exceptions=True)
        if proc.returncode is None:
            proc.kill()
            await proc.wait()

    state = parser.state
    if proc.returncode != 0 and not state.error:
        state.error = f"agy exited with code {proc.returncode}"
    if not state.finished and not state.error:
        state.error = "agy ended without a result event"
    if stderr_buf:
        logger.warning("agy stderr (first 500 chars): %s", stderr_buf[:500].decode("utf-8", "replace"))
    return state


# ---------------------------------------------------------------------------
# Hermes plugin registration
# ---------------------------------------------------------------------------

def register(ctx: Any) -> None:
    """Hermes entry point. Registers the Discord-only ``/agy`` slash command."""

    def settings() -> dict[str, Any]:
        return resolve_settings(lambda key, default: ctx.get_config(key, default))

    async def handle_agy(raw_args: str = "", source: Any = None, session_key: Any = None, **_: Any) -> None:
        cfg = settings()
        ok, reason = is_authorized(source, cfg["allowed_user_ids"])
        if not ok:
            logger.warning("agy-direct refused /agy: %s", reason)
            return None  # silent: do not reveal that the command exists to unauthorised users

        try:
            prompt = validate_prompt(raw_args, cfg["max_prompt_chars"])
        except PromptError as exc:
            return str(exc)

        if not try_acquire(cfg["max_concurrent"]):
            return "Too many Antigravity tasks are running. Try again in a moment."

        binary = resolve_binary(cfg["binary"])
        if not binary:
            release()
            return "The `agy` CLI was not found on PATH. Install it or set `binary` in the plugin settings."

        cwd = cfg["workspace"] or _session_cwd(ctx)
        argv = build_argv(binary, prompt + DISCORD_FORMAT_INSTRUCTIONS, cfg)
        started = time.monotonic()
        progress = None
        last_edit = 0.0
        last_rendered = ""

        async def ensure_progress(text: str) -> None:
            nonlocal progress
            if progress is None:
                progress = await ctx.apost_message(text)
                return
            await progress.aedit(text)

        async def on_event(state: StreamState, changed: bool) -> None:
            nonlocal last_edit, last_rendered
            if not cfg["show_progress"] or not changed:
                return
            now = time.monotonic()
            if now - last_edit < cfg["progress_interval_seconds"]:
                return
            text = render_progress(state.activity, now - started)
            if text == last_rendered:
                return
            last_edit = now
            last_rendered = text
            try:
                await ensure_progress(text)
            except Exception:  # progress is best-effort; never fail the run because of it
                logger.exception("agy-direct progress update failed")

        try:
            if cfg["show_progress"]:
                await ensure_progress(render_progress([], 0.0))
            state = await run_agy(
                argv,
                cwd=cwd,
                env=build_env(),
                timeout_seconds=cfg["timeout_seconds"],
                on_event=on_event,
            )
        except asyncio.TimeoutError:
            await _finish_progress(progress, cfg, started, "Timed out before agy finished.", [])
            return None
        except OSError:
            logger.exception("agy-direct could not start agy")
            await _finish_progress(progress, cfg, started, "Could not start the agy CLI. See the gateway log.", [])
            return None
        finally:
            release()

        elapsed = time.monotonic() - started
        if state.error:
            logger.warning("agy-direct run failed: %s", state.error)
            await _finish_progress(progress, cfg, started, f"Antigravity did not finish: {state.error}.",
                                   state.activity)
            return None

        await _finish_progress(progress, cfg, started, None, state.activity, done=True)
        footer = ""
        if cfg["show_footer"]:
            footer = f"-# Antigravity CLI · {elapsed:.1f}s · unofficial bridge"
        for part in format_parts(state.final_text, footer=footer):
            try:
                await ctx.apost_message(part)
            except Exception:
                logger.exception("agy-direct failed to post a response part")
                break
        return None

    ctx.register_command(
        "agy",
        handle_agy,
        description="Run a prompt through the Google Antigravity CLI (unofficial)",
        args_hint="<prompt>",
        argument_mode="text",
    )


async def _finish_progress(progress: Any, cfg: dict[str, Any], started: float, note: Optional[str],
                           activity: Iterable[str], done: bool = False) -> None:
    """Mark the progress message as finished, or replace it with a short error note."""
    if progress is None or not cfg["show_progress"]:
        if note:
            logger.info("agy-direct: %s", note)
        return
    elapsed = time.monotonic() - started
    if note:
        text = sanitize_mentions(note)
    else:
        text = render_progress(activity, elapsed, done=done)
    try:
        await progress.aedit(text)
    except Exception:
        logger.exception("agy-direct could not update the progress message")


def _session_cwd(ctx: Any) -> str:
    try:
        return str(ctx.session_cwd()) or os.getcwd()
    except Exception:
        return os.getcwd()
