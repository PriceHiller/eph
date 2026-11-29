# `eph` for OpenCode

OpenCode discovers this server plugin in the global `plugins/` directory.
After Home Manager activates `opencode/eph-launcher`, use `eph` with an
argument array such as `{"argv":["git","status","--short"]}`. The plugin
resolves the Home Manager link to the packaged Nix executable and takes the
working directory from OpenCode's active Location, not from the tool input.
It invokes the launcher directly with no host shell and inherits the
OpenCode server's environment. Standard input is closed, each output stream is capped at
16 KiB, and runs stop on cancellation or after five minutes.

The workspace is readable inside `eph`; OpenCode's per-file `read` rules
are not applied to commands inside the sandbox. Writes there are disposable.
Use the regular host tools for persistent edits and networked commands.

The final wildcard `shell` rule in `opencode.json` intentionally supersedes
the old shell allowlist. `shell` and `edit` now use OpenCode's approval flow,
and `eph` is allowed by default. Existing agent denials and OpenCode's saved
approvals still apply; review saved approvals if older exceptions are no
longer wanted.

OpenCode loads the TypeScript entry point directly; there is no transpilation
step in the Nix package.

From the Eph checkout, run `node --test opencode/plugins/eph/run.test.ts`.
To include the real Bubblewrap integration, set
`EPH_TEST_LAUNCHER` to the packaged `bin/eph` and run the tests using an
unwrapped Bun or Node executable with native TypeScript support, as the
OpenCode service does.
