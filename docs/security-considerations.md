# Security considerations

## Assets

- The Discord bot token and model provider keys held by Hermes.
- The AGY login stored by the Antigravity CLI.
- Files in the configured workspace.
- The host machine, which agy can act on when permissions allow.

## Trust boundaries

1. Discord user to Hermes gateway: authenticated by Discord, then checked against the plugin's allowlist.
2. Hermes to plugin: in-process. The plugin runs with Hermes' privileges.
3. Plugin to agy: a child process with a reduced environment.
4. agy to the model service and the local filesystem: controlled by agy and its permission mode.

## Controls

| Threat | Control |
| --- | --- |
| Anyone in a server runs the command | Allowlist of Discord user IDs. Empty list refuses everyone. |
| Bot or webhook triggers the command | `source.is_bot` refused. |
| Command used outside Discord | Platform must be `discord`. |
| Shell injection through the prompt | `create_subprocess_exec`, prompt as a single argv element after `--prompt=`. |
| Prompt starting with `-` read as a flag | `--prompt=<text>` form. |
| Leaking Hermes secrets to agy | Child environment limited to an allowlist. |
| Reading or copying AGY tokens | Not implemented. Auth is only through `agy login`. |
| Discord mass mentions from model output | `@everyone`, `@here`, and mention tokens neutralised. |
| Runaway processes | Per-run timeout, child killed and reaped, `max_concurrent` cap. |
| Stderr flooding memory or pipes | Stderr drained and capped at 64 KiB. |
| Silent privilege escalation | `skip_permissions` is off by default, and it must be set explicitly. |
| Install tampering | No root, no network, no credential handling. Existing plugin backed up. Uninstall requires a marker. |

## Residual risks

- With `skip_permissions: true`, agy can run commands and change files in the workspace without asking. Anyone allowed to use `/agy` can then cause those actions. Limit the allowlist and the workspace accordingly.
- The workspace is shared by all allowed users. Their prompts can read and change the same files.
- Model output is untrusted. It is shown in Discord with mentions neutralised, but links and Markdown can still mislead readers.
- agy's own behaviour, tool set, and permission modes are outside this project's control, and may change between versions.
- The plugin has not been tested against a live Hermes gateway. Behaviour under real Discord rate limits and gateway restarts is unverified.
- Progress and final messages are posted with the bot's identity. Anyone in the channel can read the replies.

## Recommendations

- Keep `skip_permissions` off unless you have a specific reason.
- Use a dedicated workspace with no secrets, credentials, or unrelated repositories.
- Keep `allowed_user_ids` short and review it when people leave.
- Run Hermes under a dedicated OS account with limited file access.
- Watch the gateway log for "agy-direct refused" entries.
