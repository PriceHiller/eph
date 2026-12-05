import { realpath } from "node:fs/promises";
import { hasErrorCode, run } from "./run.ts";

// Home Manager links this to the packaged executable, independent of the
// service's PATH, project settings, or the tool input.
const launcher = new URL("../../eph-launcher", import.meta.url);

// The subset of the OpenCode server plugin API that Eph uses.
interface ToolCallContext {
  signal: AbortSignal;
  agent: string;
  sessionID: string;
  messageID: string;
  id: string;
}

interface ToolDefinition {
  name: string;
  description: string;
  input: Record<string, unknown>;
  options: { permission: string; codemode: boolean };
  output: Record<string, unknown>;
  execute(
    input: { argv: unknown },
    context: ToolCallContext,
  ): ReturnType<typeof run>;
}

interface PluginContext {
  location: { directory: string };
  tool: {
    transform(
      register: (editor: { add(tool: ToolDefinition): void }) => void,
    ): Promise<unknown>;
  };
  permission: {
    assert(check: {
      sessionID: string;
      agent: string;
      source: { type: "tool"; messageID: string; id: string };
      action: string;
      resources: string[];
      save: string[];
    }): Promise<unknown>;
  };
}

function isArgv(value: unknown): value is string[] {
  if (!Array.isArray(value) || value.length === 0) return false;
  for (const argument of value) {
    if (typeof argument !== "string" || argument.includes("\0")) return false;
  }
  return value[0] !== "";
}

export default {
  id: "opencode-eph",
  async setup(ctx: PluginContext) {
    await ctx.tool.transform((editor) => {
      editor.add({
        name: "eph",
        description:
          "Run one command in the current workspace's disposable offline sandbox. " +
          "Use an argv array with the executable first; arguments are literal, not host shell syntax. " +
          "Home, workspace, and /tmp writes are discarded. Other host paths are generally read-only, " +
          "not hidden. Direct network access is blocked. Use the dedicated eph tool by default for " +
          "local checks, tests, builds, and formatting previews. Don't invoke eph through the host shell " +
          "or retry a command there without approval. Use the regular edit tools for intentional changes.",
        input: {
          type: "object",
          properties: {
            argv: {
              type: "array",
              minItems: 1,
              items: { type: "string" },
              description:
                'Executable followed by its arguments, e.g. ["git", "status", "--short"].',
            },
          },
          required: ["argv"],
          additionalProperties: false,
        },
        output: {
          type: "object",
          properties: {
            output: {
              type: "string",
              description:
                "Combined stdout and stderr, or a notice for long output.",
            },
            exitCode: {
              type: ["integer", "null"],
              description: "Process exit code, or null if ended by a signal.",
            },
            signal: {
              type: "string",
              description: "Signal that ended the command, if any.",
            },
            outputPath: {
              type: "string",
              description:
                "Readable log path when output is too long to show inline.",
            },
          },
          required: ["output", "exitCode"],
          additionalProperties: false,
        },
        options: { permission: "eph", codemode: false },
        async execute({ argv }, context) {
          const { signal } = context;
          signal.throwIfAborted();
          if (!isArgv(argv)) {
            throw new Error(
              "eph requires a nonempty executable and an argv array of strings without NUL bytes",
            );
          }

          await ctx.permission.assert({
            sessionID: context.sessionID,
            agent: context.agent,
            source: {
              type: "tool",
              messageID: context.messageID,
              id: context.id,
            },
            action: "eph",
            resources: ["*"],
            save: ["*"],
          });

          const executable = await realpath(launcher).catch(
            (error: unknown) => {
              if (hasErrorCode(error, "ENOENT")) {
                throw new Error(
                  "eph is not installed for OpenCode; activate the Home Manager launcher",
                );
              }
              throw error;
            },
          );
          if (!/^\/nix\/store\/[^/]+-eph-[^/]+\/bin\/eph$/.test(executable)) {
            throw new Error(
              "OpenCode's eph launcher does not resolve to the packaged Nix store executable",
            );
          }

          return run(executable, argv, ctx.location.directory, signal);
        },
      });
    });
  },
};
