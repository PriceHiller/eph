import { realpath } from "node:fs/promises";
import { run } from "./run.js";

// Home Manager links this to the packaged executable, independent of the
// service's PATH, project settings, or the tool input.
const launcher = new URL("../../eph-launcher", import.meta.url);
const maxArgs = 128;
const maxArgBytes = 32 * 1024;

export default {
  id: "opencode-eph",
  async setup(ctx) {
    await ctx.tool.transform((editor) => {
      editor.add({
        name: "eph",
        description:
          "Run one command in the current workspace's disposable offline sandbox. " +
          "Use an argv array with the executable first; arguments are literal, not host shell syntax. " +
          "Sandbox writes are discarded and no network is available. Use this for local tests, " +
          "builds, and formatting previews; use the approval-gated host tools for persistent changes.",
        input: {
          type: "object",
          properties: {
            argv: {
              type: "array",
              minItems: 1,
              maxItems: maxArgs,
              items: { type: "string", maxLength: maxArgBytes },
              description: "Executable followed by its arguments, e.g. [\"git\", \"status\", \"--short\"].",
            },
          },
          required: ["argv"],
          additionalProperties: false,
        },
        options: { permission: "eph", codemode: true },
        async execute({ argv }, context) {
          const { signal } = context;
          signal.throwIfAborted();
          if (
            !Array.isArray(argv) ||
            argv.length > maxArgs ||
            !argv[0] ||
            argv.some((arg) => typeof arg !== "string" || arg.includes("\0")) ||
            argv.reduce((bytes, arg) => bytes + Buffer.byteLength(arg) + 1, 0) > maxArgBytes
          ) {
            throw new Error("eph requires a nonempty executable and a bounded argv array without NUL bytes");
          }

          await ctx.permission.assert({
            sessionID: context.sessionID,
            agent: context.agent,
            source: { type: "tool", messageID: context.messageID, id: context.id },
            action: "eph",
            resources: ["*"],
            save: ["*"],
          });

          const executable = await realpath(launcher).catch((error) => {
            if (error.code === "ENOENT") {
              throw new Error("eph is not installed for OpenCode; activate the Home Manager launcher");
            }
            throw error;
          });
          if (!/^\/nix\/store\/[^/]+-eph-[^/]+\/bin\/eph$/.test(executable)) {
            throw new Error("OpenCode's eph launcher does not resolve to the packaged Nix store executable");
          }

          return { content: await run(executable, argv, ctx.location.directory, signal) };
        },
      });
    });
  },
};
