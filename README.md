# Hermes Antigravity Bridge

> **Unofficial, experimental proof of concept.** Not affiliated with Google, Nous Research, or Discord. It runs the official Antigravity CLI (`agy`) from a Hermes Agent plugin.

## Why this plugin exists

The goal is to use your Antigravity subscription inside Hermes Agent. Hermes has no built-in way to use Antigravity as a model provider, so this plugin calls the official Antigravity CLI (`agy`) instead, signed in with your own Google account.

With the plugin, you can run Antigravity tasks from Discord through Hermes, without a separate model API key. Hermes handles the chat and access control. `agy` does the work under your own sign-in.

## Why this approach, and the account risk

Some Hermes plugins for Antigravity call Google's models directly. They sign in, read the OAuth token, and send requests to Antigravity's API from inside Hermes, often presenting themselves as the Antigravity IDE. [`jaeyeopme/hermes-plugin-antigravity-subscription`](https://github.com/jaeyeopme/hermes-plugin-antigravity-subscription) is one example. Its README says it is now archived, and that Google suspended accounts used with it (`403 TOS_VIOLATION`). It also says that plugins which run `agy` have had accounts suspended too.

This project takes a narrower route:

- **It runs only the official `agy` binary**, the same one you install and sign in to yourself. It does not call Antigravity's API, read or copy OAuth tokens, or change client identity headers.
- **It makes one `agy` run per `/agy` command**, started by an allowed Discord user. It is not a background service or a model endpoint for Hermes.
- **It keeps the login with `agy`.** The plugin never reads, stores, or logs your credentials.

That is a difference in how the integration works, not a guarantee. Google's terms apply to your account whatever tool you use, and the archived project shows that suspensions have happened even around the official CLI. Before you use this:

- Read Google's current Antigravity terms and any rules on automated or third-party use.
- Consider a separate Google account, so a suspension does not hit your main one.
- Keep usage light and personal. Do not run it as a shared service for many people.
- Stop using the plugin if `agy` starts refusing requests from it.

This project is not endorsed by Google, and we cannot say whether any particular use complies with Google's terms.

## Contents

1. [Before you start](#1-before-you-start)
2. [Install the plugin](#2-install-the-plugin)
3. [Sign in to Antigravity](#3-sign-in-to-antigravity)
4. [Find your Discord user ID](#4-find-your-discord-user-id)
5. [Configure the plugin](#5-configure-the-plugin)
6. [Restart the gateway and check it loads](#6-restart-the-gateway-and-check-it-loads)
7. [Run your first command](#7-run-your-first-command)
8. [Read the progress messages](#8-read-the-progress-messages)
9. [Troubleshoot common problems](#9-troubleshoot-common-problems)
10. [Uninstall](#10-uninstall)

---

## 1. Before you start

You need:

- [ ] A working **Hermes Agent** install with the **Discord** gateway running.
- [ ] The **Google Antigravity CLI** (`agy`) on your `PATH`. Tested with **1.5.30**. Check with:
  ```bash
  agy --version
  ```
- [ ] An Antigravity account you can sign in with.
- [ ] Python 3.11 or newer.
- [ ] Your Discord **user ID** (step 4).

## 2. Install the plugin

```bash
git clone https://github.com/fareedfauzi/hermes-antigravity-bridge.git
cd hermes-antigravity-bridge
./install.sh
```

`install.sh`:

- copies `agy-direct/` to `~/.hermes/plugins/agy-direct/`,
- moves any existing copy to `agy-direct.bak.<timestamp>`,
- runs `hermes plugins enable agy-direct` if the `hermes` command is on your `PATH`.

It needs no root access and does not touch your Antigravity login.

If you use a custom Hermes home, set it first: `HERMES_HOME=/path/to/home ./install.sh`.

## 3. Sign in to Antigravity

The plugin never handles your credentials. Sign in with the official CLI, **as the same OS user that runs Hermes**:

```bash
agy login               # opens a browser sign-in
agy login --status      # confirm: prints the account, exits 0 when signed in
```

On a server with no browser:

```bash
agy login --no-browser  # follow the printed instructions
```

Confirm `agy login --status` works before going further.

## 4. Find your Discord user ID

1. In Discord, open **User Settings → Advanced** and turn on **Developer Mode**.
2. Right-click your name in any message or member list and choose **Copy User ID**.

Keep it as a quoted string, for example `"123456789012345678"`.

## 5. Configure the plugin

Open `~/.hermes/config.yaml` and add this block. Start from [`config/config.example.yaml`](config/config.example.yaml).

```yaml
plugins:
  enabled:
    - agy-direct
  entries:
    agy-direct:
      settings:
        allowed_user_ids:
          - "123456789012345678"   # your Discord user ID from step 4
        workspace: "/home/you/agy-workspace"   # a dedicated folder, see below
```

Only `allowed_user_ids` is required. Everything else has a safe default.

**Access is fail-closed.** An empty or missing `allowed_user_ids` means nobody can run `/agy`. Users who are not on the list get no reply.

**Pick a dedicated workspace.** Create a folder with no secrets or unrelated repositories and point `workspace` at it:

```bash
mkdir -p ~/agy-workspace
```

Common settings:

| Setting | Default | When to change it |
| --- | --- | --- |
| `binary` | `auto` | `agy` is not on the gateway's `PATH`. Give the full path, e.g. `/usr/local/bin/agy`. |
| `max_concurrent` | `2` | Raise it only if the host can handle parallel runs. |
| `timeout_seconds` | `135` | Long tasks need more time (max 600). |
| `model` | `""` | Set only if you want a specific model. |
| `skip_permissions` | `false` | Leave off. Turning it on lets agy act without asking; read [SECURITY.md](SECURITY.md) first. |
| `show_progress` | `true` | Set `false` for a single final reply. |

## 6. Restart the gateway and check it loads

Restart the Hermes gateway so it picks up the plugin, then confirm:

```bash
hermes plugins list       # agy-direct should show as enabled
```

If it is missing, enable it by hand: `hermes plugins enable agy-direct`.

## 7. Run your first command

In a Discord channel the bot can read, type:

```text
/agy ping
```

You should get `pong` back within a few seconds.

<img width="1046" height="215" alt="image" src="https://github.com/user-attachments/assets/9f1d3187-4fa8-4e1a-b7a5-38258efee3be" />

Then try a real task. Prompts that only read are the safest place to start:

```text
/agy Check CPU, memory, disk usage, Docker containers and running services. Analyze the actual results without modifying anything.
```

<img width="1073" height="765" alt="image" src="https://github.com/user-attachments/assets/2901eac9-c932-4be1-983b-6e17784c5b29" />


Tips:

- Put the full request in one message. Each `/agy` call is a fresh run with no memory of earlier ones.
- Ask for read-only work while `skip_permissions` is `false`.
- Prompts are limited to 4000 characters by default.

## 8. Read the progress messages

For each run you see:

1. **A progress message** ("Antigravity is working") that is edited as agy works. It lists the latest steps, such as `Reading a file`, `Running a command`, or `Searching the web`.
2. **The final answer**, posted as one or more messages. Long answers are split into `**Part 1/3**`, `**Part 2/3**`, and so on. The footer with the elapsed time appears on the last part.

If agy fails, the progress message changes to a short reason, for example `Timed out before agy finished.`

## 9. Troubleshoot common problems

| What you see | What to do |
| --- | --- |
| No reply to `/agy` | Check your ID is in `allowed_user_ids` as a quoted string. Unauthorised users get no reply by design. |
| `The agy CLI was not found on PATH.` | Set `binary` to the absolute path of `agy`. The gateway's `PATH` can be shorter than your shell's. |
| `Too many Antigravity tasks are running.` | Wait for the current run to finish, or raise `max_concurrent`. |
| `Timed out before agy finished.` | Raise `timeout_seconds`, or make the prompt smaller. |
| `agy finished with status ...` | Run the same prompt by hand: `agy -p "..." --output-format stream-json` to see the full output. |
| Login works in your shell but not in the bot | The gateway may run as a different user or with a different `HOME`. Run `agy login --status` as the gateway's user. |
| `falling back to file` in logs | Normal on headless servers without a keyring. |

More detail is in [docs/troubleshooting.md](docs/troubleshooting.md).

## 10. Uninstall

```bash
./uninstall.sh                     # removes the plugin files only
hermes plugins remove agy-direct   # also removes its config entry
```

`uninstall.sh` deletes a folder only when it was installed by `install.sh`. It leaves your Antigravity login, Hermes core, and other plugins alone.

---

## How it works (short version)

```mermaid
flowchart LR
    U[Discord user] -->|/agy prompt| D[Hermes Discord gateway]
    D --> P[agy-direct plugin]
    P -->|access check, validation, concurrency cap| P
    P -->|exec, no shell| A[agy --output-format stream-json]
    A -->|events| P
    P -->|progress edits| D
    P -->|final answer, chunked| D
    D --> U
```

- The plugin checks the platform (Discord only), that the author is not a bot, and that the user is on the allowlist.
- It runs `agy` with `asyncio.create_subprocess_exec` (no shell) and a minimal environment. Hermes secrets such as the bot token are not passed on.
- It reads agy's streamed JSON events to drive the progress message, then sends the answer in Discord-sized parts. Mentions such as `@everyone` are neutralised.

Full write-up: [docs/technical-writeup.md](docs/technical-writeup.md).

## Limitations

- **Experimental.** Built against Hermes Agent's plugin API and `agy` 1.5.30. Hermes or `agy` updates may break it.
- **One shared workspace and login.** Every allowed user works in the same folder as the same Antigravity account.
- **No conversation memory.** Each `/agy` is a new run.
- **Permission prompts are not answered from Discord.** Actions that need approval may stall until the timeout.
- **Discord only.** No Telegram, Slack, or other platforms.
- **Automated tests cover the plugin logic only** (55 `unittest` tests with a fake Hermes context and a fake `agy`). The screenshot above is the only live evidence in this repo.

## Security

Read [SECURITY.md](SECURITY.md) and [docs/security-considerations.md](docs/security-considerations.md) before enabling the bot for other people.

## Disclaimer

Google, Antigravity, `agy`, Discord, and Hermes Agent belong to their respective owners. This project is provided under the MIT license, without warranty.

## Credits

- [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research.
- The Google Antigravity CLI (`agy`).
- Built by [fareedfauzi](https://github.com/fareedfauzi).
