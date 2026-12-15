# Troubleshooting

**`/agy` gives no response.** Check that the plugin is enabled (`hermes plugins list`), that your Discord user ID is in `allowed_user_ids` as a quoted string, and that the gateway log shows `agy-direct refused` only for unauthorised users. Unauthorised users get no reply by design.

**"The `agy` CLI was not found on PATH."** Set `binary` to an absolute path, for example `/usr/local/bin/agy`, in the plugin settings. The Hermes service may have a shorter PATH than your shell.

**"Too many Antigravity tasks are running."** Raise `max_concurrent` or wait for the current runs to finish.

**"Timed out before agy finished."** Raise `timeout_seconds` (and keep `cli_print_timeout_seconds` below it), or simplify the prompt.

**"agy finished with status ..."** The result event reported a non-success status. Run the same prompt by hand with `agy -p "..." --output-format stream-json` to see the full event.

**Login works in your shell but not in the bot.** The Hermes service runs with its own environment. The plugin passes only PATH, HOME, locale, XDG, and D-Bus session variables to agy. Make sure HOME points to the account that ran `agy login`. Then run `agy login --status` as that same user.

**`Failed to load stored token from keyring, falling back to file`.** This message appears on headless systems without a Secret Service provider. agy then uses file-based storage. It is not an error by itself.

**Messages are cut off or show as plain text.** Discord limits messages to 2000 characters, and the plugin splits longer answers into parts. Tables and HTML are not rendered by Discord.

**Progress message does not update.** Progress edits are throttled to `progress_interval_seconds`, and only changes in tool activity trigger an edit. Set `show_progress: false` to disable it, or check that the gateway can edit its own messages.

**Files were not installed.** Run `install.sh` again. If `~/.hermes/plugins/agy-direct` contains a `.bak.*` folder, the previous install was moved there.
