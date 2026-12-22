---
name: Sandboxed Run
description: Run local checks, tests, builds, and formatting previews with the eph tool. Covers literal arguments, shell syntax inside the sandbox, and when to request host approval.
---

Use the dedicated `eph` tool from the active OpenCode workspace. Choose a
short session ID for your task. Pass the executable first in `argv`:

```json
{
  "action": "use",
  "id": "check",
  "argv": ["python3", "-m", "json.tool", "config.json"]
}
```

If you need pipes or redirection, run a shell **inside** `eph`:

```json
{
  "action": "use",
  "id": "check",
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
the shell script. Reuse the same ID for related calls, one at a time. Use
different IDs for parallel work. Home and workspace changes persist even
after failure and can hide host edits. `/tmp` is fresh each call.
Host processes are visible. Each invocation has private IPC and can signal
its own processes. Stop background jobs before the command exits.
For host diagnostics, `/sys` and process statistics are visible. Network
tools see private loopback. GPU devices and host process descriptors are
restricted. Live system unit queries need Eph's optional systemd proxy;
`systemctl --root=/ is-enabled UNIT` checks unit files without a bus.
If enabled, run `eph-telemetry` inside the sandbox to read host network and
GPU counters. It returns one JSON snapshot per call.
Commands have no default timeout. For commands that might hang, set a deadline
inside the sandbox, for example `"argv": ["timeout", "30s", "my-test"]`.

List sessions with `{"action":"list"}`. To discard your task's changes,
use `{"action":"reset","id":"check"}` or remove the session with
`{"action":"destroy","id":"check"}`. Only clean up sessions you created.

Check the exit status and combined stdout/stderr. For long output, inspect the
returned log path with the read tool as needed. If the command needs direct
network access or persistent host writes, explain why and request approval
through the host shell. Don't retry outside `eph` automatically. Use the normal
edit tools for intentional file changes.
