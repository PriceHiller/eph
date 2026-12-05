---
name: Sandboxed Run
description: Run local checks, tests, builds, and formatting previews with the eph tool. Covers literal arguments, shell syntax inside the sandbox, and when to request host approval.
---

Use the dedicated `eph` tool from the active OpenCode workspace. Pass the
executable first, followed by one string per argument:

```json
{ "argv": ["python3", "-m", "json.tool", "config.json"] }
```

If you need pipes or redirection, run a shell **inside** `eph`:

```json
{
  "argv": [
    "sh",
    "-c",
    "python3 -m json.tool \"$1\" > /tmp/formatted.json && cat /tmp/formatted.json",
    "check",
    "config.json"
  ]
}
```

Pass variable values as separate arguments rather than interpolating them into
the shell script. Scratch files and workspace changes disappear when the call
ends, so read any output you need before exiting.

Check the exit status and combined stdout/stderr. For long output, inspect the
returned log path with the read tool as needed. If the command needs direct
network access or persistent host writes, explain why and request approval
through the host shell. Don't retry outside `eph` automatically. Use the normal
edit tools for intentional file changes.
