# `eph` for OpenCode

OpenCode discovers the server and TUI plugins in the global `plugins/` directory.
After Home Manager activates `opencode/eph-launcher`, use the `eph` tool:

| Task                      | Input                                                   |
| ------------------------- | ------------------------------------------------------- |
| Create or reuse a session | `{"action":"use","id":"build","argv":["cargo","test"]}` |
| List workspace sessions   | `{"action":"list"}`                                     |
| Clear changes             | `{"action":"reset","id":"build"}`                       |
| Remove a session          | `{"action":"destroy","id":"build"}`                     |

IDs are shared with the CLI and independent of OpenCode conversations.
Reuse one ID for sequential commands and separate IDs for parallel work.

The plugin resolves the Home Manager link to the packaged Nix executable and takes the
working directory from OpenCode's active Location, not from the tool input.
It uses a fixed shell wrapper to merge stdout and stderr before executing the
launcher. Arguments are passed literally, not evaluated by the shell. The
launcher inherits the OpenCode server's environment. Standard input comes from
`/dev/null`: it can be reopened through `/dev/stdin` and returns EOF. For input
data, use a shell inside `eph` to pipe or redirect it. Commands run until they
exit or you cancel them in OpenCode. To set a deadline for one command, use
`"argv":["timeout","10m","cargo","test"]`.

Every two seconds, the TUI shows elapsed time and the latest line of combined
output above the prompt, labeled by session ID. Until the first output it shows
`no output yet`. After ten seconds of silence it shows how long ago the command
last produced output. The preview uses the most recent 2 KiB and strips terminal
controls. It disappears when the command finishes.

Combined output streams through a pipe to a private temporary file. Results up
to 32 KiB and 2,000 lines are returned inline; longer results give the agent
a path to read.
As with OpenCode's `shell` tool, exit status is recorded separately. Successful
commands have no status line; failures get an exit-code notice after the output.
Failed commands with long output also show up to 20 lines and 2 KiB from the end
of the captured log. The log keeps the first 64 MiB and reports if later output
was discarded. Retained logs are scheduled for removal after 24 hours while
the OpenCode server stays running.

The workspace is readable inside `eph`; OpenCode's per-file `read` rules
are not applied to commands inside the sandbox. Home and workspace writes
persist in that session and can hide host edits. `/tmp` is fresh each call.
Use the regular host tools for persistent edits and networked commands.

The final wildcard `shell` rule in `opencode.json` intentionally supersedes
the old shell allowlist. `shell` and `edit` now use OpenCode's approval flow,
and `eph` is allowed by default. Existing agent denials and OpenCode's saved
approvals still apply; review saved approvals if older exceptions are no
longer wanted.

OpenCode loads the TypeScript and TSX entry points directly; there is no
transpilation step in the Nix package.

From the Eph checkout, run `node --test opencode/plugins/eph/run.test.ts`.
To include the real Bubblewrap integration, set
`EPH_TEST_LAUNCHER` to the packaged `bin/eph` and run the tests using an
unwrapped Bun or Node executable with native TypeScript support, as the
OpenCode service does.
