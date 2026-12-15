# Technical write-up

## Goal

Show how a Hermes Agent plugin can hand a prompt to the official Antigravity CLI and report its progress back in Discord, without model-provider emulation and without touching Hermes core.

## Verified interfaces

These were checked against `NousResearch/hermes-agent` source files and the `agy` CLI:

| Area | Source | What the plugin relies on |
| --- | --- | --- |
| Command registration | `hermes_cli/plugins_context.py` | `ctx.register_command(name, handler, description, args_hint, argument_mode, busy_policy)`. Handler `fn(raw_args, ...)`. |
| Handler context | `hermes_cli/plugin_command_dispatch.py` | Context keywords (`source`, `session_id`, `session_key`, `platform`) are passed only when the handler declares them. |
| Messaging | `hermes_cli/plugin_messages.py` | `await ctx.apost_message(text)` returns a handle; `await handle.aedit(text)`. Sync forms refuse on the event loop. |
| Message clamp | `gateway/plugin_messages.py` | Text is clamped with an ellipsis and never split, so the plugin must chunk itself. |
| Settings | `hermes_cli/plugins_context.py` | `ctx.get_config(key, default)` reads `plugins.entries.<id>.settings.<key>`. |
| Session identity | `gateway/session.py` | `SessionSource.platform`, `user_id`, `is_bot`. |
| Discord limits | `plugins/platforms/discord/adapter.py` | `MAX_MESSAGE_LENGTH = 2000`. |
| Manifest | `hermes_cli/plugins_manifest.py` | `manifest_version: 2`; unknown fields only warn. |
| Enablement | `hermes_cli/plugins.py`, `plugins_discovery.py` | User plugins in `~/.hermes/plugins/<name>/`; enabled via `plugins.enabled`. |
| Return value | `gateway/run_inbound_hooks.py` | A returned string is sent as the reply. Returning `None` sends nothing, so the plugin posts its own messages. |

The `agy` CLI (1.5.30) was checked with `agy --help` and a live print-mode run. Relevant flags: `--prompt`, `--output-format stream-json`, `--print-timeout`, `--disable-slash-commands`, `--model`, `--dangerously-skip-permissions`. Auth is `agy login` with `--status` and `--no-browser`.

## Stream format

A run produces NDJSON lines:

```json
{"event":"init","conversation_id":"<uuid>","init":{"cwd":"...","tools":["..."],"permission_mode":"request-review"}}
{"event":"step_update","conversation_id":"<uuid>","step_index":1,"state":"ACTIVE","step_type":"user_input"}
{"event":"step_update","step_update":{"step_type":"tool","state":"ACTIVE","tool_name":"read_file","tool_info":{}}}
{"event":"step_update","step_update":{"step_type":"agent_response","state":"ACTIVE","text_delta":"Hel"}}
{"event":"result","result":{"conversation_id":"<uuid>","status":"SUCCESS","response":"Hello\n","duration_seconds":2.7,"num_turns":1,"usage":{}}}
```

The parser accepts both the flat and the nested `step_update` shapes. Unknown events and malformed lines are counted and skipped. A missing `result` event, or a non-`SUCCESS` status, is reported as an error.

## Component map

- `StreamParser`: NDJSON to `StreamState` (activity labels, streamed text, final response, status).
- `run_agy`: subprocess with stdin closed, stdout parsed line by line, stderr drained into a capped buffer, a deadline enforced, and the child killed and reaped on timeout or error.
- `render_progress`: header, elapsed time, and the last 12 activity labels, within 1800 characters.
- `chunk_markdown` / `format_parts`: line-based chunking with fence repair and part headers.
- `sanitize_mentions`: zero-width space inserted into `@everyone`, `@here`, and mention tokens.
- `is_authorized`: fail-closed Discord allowlist check.
- `register`: wires the handler and `register_command`.

## Concurrency

A module-level counter limits simultaneous runs to `max_concurrent`. The slot is taken before the subprocess starts and released in a `finally` block. Requests beyond the limit are refused immediately rather than queued, so a slow run cannot back up the gateway.

## Progress throttling

Progress is driven by parsed events. An edit is sent only if the rendered text changed and at least `progress_interval_seconds` has passed since the last edit. Elapsed time appears in the header, so the text changes only when activity changes.

## Testing

Run from the repository root:

```bash
python3 -m unittest discover -s tests -v
```

The suite uses only `unittest`. `tests/_load.py` loads `agy-direct/__init__.py` by path, because the directory name has a hyphen. `test_handler_flow.py` runs the registered handler against a fake Hermes context and a real shell script that stands in for `agy`. Nothing is run against a live Hermes gateway or Discord.

## Known gaps

See the README's Limitations. The automated suite covers plugin logic only. A live run on a Hermes gateway and Discord is shown in `screenshots/live-run-discord.png`, but there is no automated end-to-end test.
