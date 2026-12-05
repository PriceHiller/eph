import { spawn } from "node:child_process";
import { mkdtemp, open, rm } from "node:fs/promises";
import { constants, tmpdir } from "node:os";
import { join } from "node:path";

const inlineBytes = 32 * 1024;
const inlineLines = 2000;
const tailBytes = 2048;
const tailLines = 20;
const logBytes = 64 * 1024 * 1024;
const logLifetime = 24 * 60 * 60 * 1000;
const timeLimit = 5 * 60 * 1000;

export async function run(
  executable: string,
  argv: readonly string[],
  cwd: string,
  signal: AbortSignal,
  timeout = timeLimit,
) {
  signal.throwIfAborted();
  const directory = await mkdtemp(join(tmpdir(), "opencode-eph-"));
  const path = join(directory, "output.log");
  const remove = () => rm(directory, { recursive: true, force: true });
  let retain = false;
  try {
    const file = await open(path, "wx+", 0o600);
    try {
      let size = 0;
      let capped = false;
      const result = await execute(
        executable,
        argv,
        cwd,
        signal,
        timeout,
        async (chunk) => {
          const kept = Math.min(chunk.length, logBytes - size);
          if (kept > 0) await file.writeFile(chunk.subarray(0, kept));
          size += kept;
          capped ||= kept < chunk.length;
        },
      ).catch((error: unknown) => {
        if (hasErrorCode(error, "E2BIG")) {
          throw new Error(
            "eph could not start: the arguments and environment exceed the operating system's exec limits (E2BIG)",
            { cause: error },
          );
        }
        throw error;
      });
      const { code, exitSignal } = result;
      const exitNotice = exitSignal
        ? `Exit code: ${128 + constants.signals[exitSignal]} (${exitSignal})`
        : code !== 0
          ? `Exit code: ${code ?? "unknown"}`
          : undefined;
      const format = (text: string, outputPath?: string) => ({
        content: [
          {
            type: "text" as const,
            text: exitNotice
              ? `${text}${text.endsWith("\n") ? "" : "\n"}${exitNotice}`
              : text,
          },
        ],
        output: {
          output: text,
          exitCode: code,
          ...(exitSignal && { signal: exitSignal }),
          ...(outputPath && { outputPath }),
        },
        metadata: {
          ...(code !== null && { exit: code }),
          ...(exitSignal && { signal: exitSignal }),
          ...(outputPath && { outputPath }),
        },
      });
      if (size === 0) return format("(no output)");

      async function read(offset: number): Promise<Buffer> {
        const buffer = Buffer.alloc(size - offset);
        for (let used = 0; used < buffer.length;) {
          const { bytesRead } = await file.read(
            buffer,
            used,
            buffer.length - used,
            offset + used,
          );
          if (bytesRead === 0) return buffer.subarray(0, used);
          used += bytesRead;
        }
        return buffer;
      }

      if (size <= inlineBytes) {
        const text = (await read(0)).toString("utf8");
        if (text.replace(/\n$/, "").split("\n").length <= inlineLines)
          return format(text);
      }
      const notice = capped
        ? `Output exceeded the 64 MiB log limit; later output was discarded. Use the read tool to inspect the captured output: ${path}`
        : `Output was too long to show inline. Use the read tool to inspect the full output: ${path}`;
      let message = notice;
      if (code !== 0) {
        const tail = await read(Math.max(0, size - tailBytes));
        let start = 0;
        while (start < tail.length && (tail[start]! & 0xc0) === 0x80) start++;
        const excerpt = tail
          .toString("utf8", start)
          .replace(/\n$/, "")
          .split("\n")
          .slice(-tailLines)
          .join("\n");
        message += `\n\nTail of ${capped ? "captured " : ""}output:\n${excerpt}`;
      }
      await file.close();
      retain = true;
      return format(message, path);
    } finally {
      if (!retain) await file.close();
    }
  } finally {
    if (retain) {
      setTimeout(() => void remove().catch(() => {}), logLifetime).unref();
    } else {
      await remove();
    }
  }
}

function execute(
  executable: string,
  argv: readonly string[],
  cwd: string,
  signal: AbortSignal,
  timeout: number,
  write: (chunk: Buffer) => Promise<void>,
): Promise<{ code: number | null; exitSignal: NodeJS.Signals | null }> {
  signal.throwIfAborted();
  return new Promise((resolve, reject) => {
    // Share one pipe before exec, without interpolating any command arguments.
    // Use /dev/null for stdin so programs can reopen it through /dev/stdin.
    const child = spawn(
      "/bin/sh",
      ["-c", 'exec "$@" 2>&1', "eph", executable, "--", ...argv],
      {
        cwd,
        shell: false,
        detached: true,
        stdio: ["ignore", "pipe", "inherit"],
      },
    );
    let failure: unknown;
    const abort = () => stop(new Error("eph cancelled"));
    const timer = setTimeout(() => stop(new Error("eph timed out")), timeout);

    function stop(error: unknown) {
      failure ??= error;
      if (child.pid !== undefined) {
        try {
          process.kill(-child.pid, "SIGKILL");
        } catch (error) {
          if (!hasErrorCode(error, "ESRCH")) failure = error;
        }
      }
      // Don't get stuck waiting for inherited pipe descriptors after teardown.
      child.stdout.destroy();
    }

    child.on("error", (error) => stop(error));
    const outputDone = (async () => {
      for await (const chunk of child.stdout) await write(chunk);
    })().catch(stop);
    child.once("close", async (code, exitSignal) => {
      await outputDone;
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
      if (failure) {
        reject(failure);
        return;
      }
      resolve({ code, exitSignal });
    });
    signal.addEventListener("abort", abort, { once: true });
  });
}

export function hasErrorCode(error: unknown, code: string): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "code" in error &&
    error.code === code
  );
}
