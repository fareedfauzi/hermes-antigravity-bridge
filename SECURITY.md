# Security Policy

This is an unofficial, experimental proof of concept. It is not affiliated with Google, Nous Research, or Discord, and it is not production software.

## Reporting a vulnerability

Open a private security advisory on GitHub for this repository, or contact the maintainer through GitHub. Do not post exploit details in public issues.

## Scope and design decisions

- **Discord only.** The `/agy` command refuses any other platform.
- **Fail-closed access control.** An empty `allowed_user_ids` list means nobody can run the command. Bot and webhook authors are refused.
- **No shell.** agy is started with `asyncio.create_subprocess_exec`. The prompt is one argv element (`--prompt=...`), so shell metacharacters are not interpreted.
- **Minimal child environment.** agy receives only PATH, HOME, locale, XDG and D-Bus session variables. Hermes secrets such as the Discord token and model provider keys are not passed on.
- **No credential handling.** The plugin never reads, copies or prints AGY tokens. Authentication is done by the official `agy login` flow.
- **Mention neutralisation.** `@everyone`, `@here`, user and role mentions are broken with a zero-width space before posting.
- **Permissions are off by default.** `skip_permissions` is `false`. Setting it to `true` adds `--dangerously-skip-permissions`, which lets agy act without asking. Only enable it on a machine and workspace you trust, and never for untrusted users.
- **Bounded runs.** Concurrency is capped (`max_concurrent`), each run has a hard timeout, and the child process is killed on timeout.
- **Workspace scope.** agy runs in the configured `workspace` directory. Point it at a dedicated folder, not your home directory or a repository with secrets.

See `docs/security-considerations.md` for the full threat model.
