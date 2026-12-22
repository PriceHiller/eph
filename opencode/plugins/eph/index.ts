import { realpath } from "node:fs/promises";
import { hasErrorCode, run, type ReportProgress } from "./run.ts";

// Home Manager links this to the packaged executable, independent of the
// service's PATH, project settings, or the tool input.
const launcher = new URL("../../eph-launcher", import.meta.url);

// The subset of the OpenCode server plugin API that Eph uses.
interface ToolCallContext {
  signal: AbortSignal;
  progress: ReportProgress;
  agent: string;
  sessionID: string;
  messageID: string;
  id: string;
}

interface SessionInput {
  action?: unknown;
  id?: unknown;
  argv?: unknown;
}

interface ToolDefinition {
  name: string;
  description: string;
  input: Record<string, unknown>;
  options: { permission: string; codemode: boolean };
  output: Record<string, unknown>;
  execute(
    input: SessionInput,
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

const sessionId = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/;

export function sessionArgs({ action, id, argv }: SessionInput): string[] {
  if (action === "list") {
    if (id !== undefined || argv !== undefined)
      throw new Error("list takes neither id nor argv");
    return ["session", "list"];
  }
  if (action !== "use" && action !== "reset" && action !== "destroy")
    throw new Error("eph requires action: use, list, reset or destroy");
  if (typeof id !== "string" || !sessionId.test(id))
    throw new Error(`${action} requires a valid session id, e.g. "build"`);
  if (action === "use") {
    if (!isArgv(argv))
      throw new Error(
        "use requires a nonempty executable and an argv array of strings without NUL bytes",
      );
    return ["session", action, id, "--", ...argv];
  }
  if (argv !== undefined) throw new Error(`${action} takes no argv`);
  return ["session", action, id];
}

export default {
  id: "opencode-eph",
  async setup(ctx: PluginContext) {
    await ctx.tool.transform((editor) => {
      editor.add({
        name: "eph",
        description:
          'Run a command in a named offline sandbox: {"action":"use","id":"build","argv":["cargo","test"]}. ' +
          'No default timeout. To set a deadline, start argv with "timeout", "30s" or another duration. ' +
          "Reuse the same id for related commands, one at a time. Home and workspace writes persist " +
          "in the session and can hide host edits. /tmp is fresh each call. " +
          "Host processes are visible. IPC is private and signals are scoped to this call. Avoid background jobs. " +
          "Other host paths are generally readable. Direct external networking is blocked. Use eph by default for " +
          "local checks, tests, builds, and formatting previews. Don't invoke eph through the host shell " +
          "or retry a command there without approval. Use the regular edit tools for intentional changes.",
        input: {
          type: "object",
          properties: {
            action: {
              type: "string",
              enum: ["use", "list", "reset", "destroy"],
              description:
                "use: create or reuse a session and run argv. list: show IDs, no other fields. reset: clear changes. destroy: remove session.",
            },
            id: {
              type: "string",
              pattern: sessionId.source,
              description:
                "Workspace-local session name, e.g. build. Required except for list.",
            },
            argv: {
              type: "array",
              minItems: 1,
              items: { type: "string" },
              description:
                'Only for use: executable and literal arguments, e.g. ["git","status"]. Omit eph and session flags.',
            },
          },
          required: ["action"],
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
        async execute(input, context) {
          const { signal } = context;
          signal.throwIfAborted();
          const argv = sessionArgs(input);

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

          return run(
            executable,
            argv,
            ctx.location.directory,
            signal,
            context.progress,
          );
        },
      });
    });
  },
};
