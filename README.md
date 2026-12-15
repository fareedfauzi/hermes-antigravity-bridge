# Hermes Antigravity Bridge

> **Unofficial, experimental proof of concept.** This project is not affiliated with, endorsed by, or supported by Google, Nous Research, or Discord. It drives the official Antigravity CLI (`agy`) from a Hermes Agent plugin. It has not been run end to end on a live Hermes gateway; see [Known Limitations](#known-limitations).

## Overview

`agy-direct` is a lightweight Hermes Agent plugin that adds a Discord-only `/agy <prompt>` slash command. The command runs the prompt through the Google Antigravity CLI, streams agent activity into a live Discord progress message, and posts the final answer as Discord-sized Markdown.

The plugin is intentionally small:

- Standard library only (`asyncio`, `json`, `re`). No new dependencies.
- No Hermes core changes. It uses the public plugin API (`register_command`, `apost_message`, `get_config`).
- No model provider emulation, no token extraction, no database, no background services.

## Demonstration

No live demonstration is published yet. [`screenshots/`](screenshots/README.md) is a placeholder folder and contains no fabricated images. The behaviour described below is covered by the unit tests in `tests/`, which use a fake `agy` executable and a fake Hermes context.

## Why Not a Model Provider?

Hermes can route models through providers. Antigravity is an agent product with its own tools, login, and workspace model, and `agy` is its supported command-line entry point. Emulating a model endpoint would mean reproducing private protocols and credentials, which this project refuses to do. Calling the official CLI keeps authentication, updates, and tool behaviour under Google's control and is easier to audit.

## Architecture

```mermaid
flowchart LR
    U[Discord user] -->|/agy prompt| D[Hermes Discord gateway]
    D -->|slash command| P[agy-direct plugin]
    P -->|access check, validation, concurrency| P
    P -->|asyncio exec, no shell| A[agy CLI --output-format stream-json]
    A -->|NDJSON events| P
    P -->|throttled progress edits| D
    P -->|chunked final answer| D
    D --> U
```

## How It Works

1. Hermes routes `/agy` to the plugin's handler with the platform, user, and session context.
2. The handler refuses unless the session is Discord, the author is a human, and the user ID is on the allowlist. An empty allowlist refuses everyone.
3. The prompt is validated (non-empty, under `max_prompt_chars`, no NUL bytes). Discord formatting rules are appended to the prompt sent to agy, not shown in any preview.
4. A concurrency slot is taken. If none is free, the user gets an immediate "try again" reply.
5. `agy` starts with `asyncio.create_subprocess_exec`, using `--output-format stream-json`, `--print-timeout`, and `--disable-slash-commands`. No shell is involved.
6. Each NDJSON line is parsed. `step_update` tool events become friendly labels in the progress message, which is edited at most every 1.5 seconds and only when its text changes.
7. On the `result` event, the progress message is marked finished and the response is chunked, sanitised, and posted in numbered parts.

## Prerequisites

- Python 3.11 or newer (the plugin is tested on 3.14).
- A working Hermes Agent install with the Discord gateway configured.
- The Google Antigravity CLI (`agy`) installed and on `PATH`, version tested: **1.5.30**.
- An Antigravity account signed in with `agy login`.

## Installation

```bash
git clone https://github.com/fareedfauzi/hermes-antigravity-bridge.git
cd hermes-antigravity-bridge
./install.sh
```

`install.sh` copies `agy-direct/` into `~/.hermes/plugins/agy-direct/`, backs up any existing copy, and runs `hermes plugins enable agy-direct` when the Hermes CLI is available. It needs no root and does not touch credentials. Then merge `config/config.example.yaml` into `~/.hermes/config.yaml` and restart the gateway.

Uninstall with `./uninstall.sh`. It removes only folders that carry this project's marker file. Run `hermes plugins remove agy-direct` to drop the config entry as well.

## Authentication

The plugin does not handle AGY credentials. Sign in with the official CLI:

```bash
agy login              # opens the browser sign-in flow
agy login --status     # prints the signed-in account and method; exits 0 when signed in
agy login --no-browser # for machines without a browser; follow the printed instructions
```

Things observed during testing:

- Storage fallback: on a headless Linux machine without a Secret Service provider, `agy` logs `Failed to load stored token from keyring, falling back to file` and continues with file-based token storage. This is expected on servers. Protect the home directory accordingly.
- Over SSH, the plugin's child environment is limited to an allowlist, and it does not forward `SSH_AUTH_SOCK`. If `agy login --status` works in your shell but `/agy` fails, check which environment variables your Hermes service runs with. See [docs/troubleshooting.md](docs/troubleshooting.md).

Note: there is no `agy auth` subcommand; use `agy login`.

## Configuration

All settings live under `plugins.entries.agy-direct.settings` in `~/.hermes/config.yaml`. See [`config/config.example.yaml`](config/config.example.yaml).

| Setting | Default | Meaning |
| --- | --- | --- |
| `binary` | `auto` | `agy` from `PATH`, or an absolute path |
| `workspace` | `""` | Directory agy runs in. Empty uses the session directory. |
| `timeout_seconds` | `135` | Hard limit enforced by the plugin (10 to 600) |
| `cli_print_timeout_seconds` | `120` | Passed to agy as `--print-timeout` |
| `max_concurrent` | `2` | Simultaneous runs before users see "busy" |
| `max_prompt_chars` | `4000` | Prompt length limit |
| `skip_permissions` | `false` | Adds `--dangerously-skip-permissions`. Read [SECURITY.md](SECURITY.md) first. |
| `model` | `""` | Passed as `--model` only when set |
| `allowed_user_ids` | `[]` | Discord user IDs allowed to run `/agy`. Empty means nobody. |
| `show_progress` | `true` | Live progress message |
| `progress_interval_seconds` | `1.5` | Minimum time between progress edits |
| `show_footer` | `true` | Completion time line on the last part |

## Usage

In a Discord channel the bot can read:

```text
/agy summarise the README in the current workspace
```

The bot first posts a progress message, then edits it while agy works, and finally posts the answer.

## Live Agent Activity

Progress shows the most recent tool steps (for example "Reading a file", "Running a command", "Searching the web"). Unknown tool names show as "Using tool: <name>" with characters outside `[a-z0-9_]` removed. The list is capped at 12 entries, with a count of earlier steps. The message never shows raw arguments, file contents, or command output.

## Discord Formatting

The plugin appends these instructions to the prompt sent to agy (not to the visible prompt): use standard Markdown, fenced code blocks with language tags, no tables or HTML, headings no larger than `###`, and no mentions. Discord does not render tables, so answers that use them will show as plain text.

## Long Responses

Discord limits messages to 2000 characters. The plugin targets about 1700 characters per part, which leaves room for the part header and footer.

- Parts are numbered `**Part i/n**`. The footer appears on the last part only.
- Splits happen at line boundaries. A long line is split by characters.
- Indentation is never stripped. The plugin uses its own chunker rather than Hermes' `base_chunking` helper, because that helper strips leading whitespace from the remainder after each split.
- If a split falls inside a fenced code block, the chunk is closed and the next one reopens the same fence with its language tag.
- Mentions are neutralised in every part.

## Security Considerations

- Discord only, with fail-closed allowlisting, and bot authors refused.
- No shell. The prompt is one argv element.
- Minimal child environment, so Hermes secrets are not passed to agy.
- No credential reads, copies, or logging.
- Permissions prompts are not bypassed by default (`skip_permissions: false`).
- Concurrency and time limits.

The full threat model is in [docs/security-considerations.md](docs/security-considerations.md).

## Known Limitations

- **Not tested on a live Hermes gateway.** The sandbox used to build this does not run Hermes or Discord. The Hermes APIs were checked against the `NousResearch/hermes-agent` source at the time of writing, and the `agy` flags against `agy --help`, 1.5.30. The handler flow is tested with a fake Hermes context and a fake `agy` executable.
- **Permission prompts.** In print mode, agy's permission behaviour depends on its own configuration. Actions that need approval may stall until the timeout. There is no interactive approval path from Discord.
- **Progress granularity.** Only tool steps and streamed text are visible. Long silent model thinking shows only the header and elapsed time.
- **Single workspace.** All users share the configured workspace and agy account.
- **Output limit.** Responses longer than 8 parts are truncated with a note.
- **No conversation continuity.** Each `/agy` call is a fresh agy run. The plugin does not pass `--continue` or `--conversation`.

## Future Possibilities

- Per-user workspaces and conversation continuation with `--conversation`.
- Approval buttons for permission requests.
- Support for attachments and images.
- An end-to-end test harness against a disposable Hermes gateway and test Discord server.

## Disclaimer

This is an unofficial proof of concept. Google, Antigravity, and `agy` are trademarks or products of their respective owners. The author is not affiliated with them. The software is provided under the MIT license, without warranty. Use it at your own risk, especially with `skip_permissions` enabled.

## Credits

- The Hermes Agent project by Nous Research.
- The Google Antigravity CLI (`agy`).
- Built by [fareedfauzi](https://github.com/fareedfauzi).
