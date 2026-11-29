import { spawn } from "node:child_process";
import type { Readable } from "node:stream";

const outputLimit = 16 * 1024; // per stream
const timeLimit = 5 * 60 * 1000;

function capture(stream: Readable): () => string {
  const buffer = Buffer.alloc(outputLimit);
  let used = 0;
  let truncated = false;
  stream.on("data", (chunk: Buffer) => {
    const kept = Math.min(chunk.length, buffer.length - used);
    if (kept > 0) chunk.copy(buffer, used, 0, kept);
    used += kept;
    truncated ||= kept < chunk.length;
  });
  return () => buffer.toString("utf8", 0, used) + (truncated ? "\n[output truncated]" : "");
}

export function run(
  executable: string,
  argv: readonly string[],
  cwd: string,
  signal: AbortSignal,
  timeout = timeLimit,
): Promise<string> {
  signal.throwIfAborted();
  return new Promise<string>((resolve, reject) => {
    const child = spawn(executable, ["--", ...argv], {
      cwd,
      env: {},
      shell: false,
      detached: true,
      stdio: ["pipe", "pipe", "pipe"],
    });
    const stdout = capture(child.stdout);
    const stderr = capture(child.stderr);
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
      child.stderr.destroy();
    }

    child.on("error", (error) => stop(error));
    child.stdin.on("error", (error) => {
      if (!hasErrorCode(error, "EPIPE")) stop(error);
    });
    child.once("close", (code, exitSignal) => {
      clearTimeout(timer);
      signal.removeEventListener("abort", abort);
      if (failure) {
        reject(failure);
        return;
      }
      resolve([
        exitSignal ? `eph terminated by ${exitSignal}` : `eph exited with code ${code}`,
        `stdout:\n${stdout()}`,
        `stderr:\n${stderr()}`,
      ].join("\n"));
    });
    child.stdin.end();
    signal.addEventListener("abort", abort, { once: true });
  });
}

export function hasErrorCode(error: unknown, code: string): boolean {
  return typeof error === "object" && error !== null && "code" in error && error.code === code;
}
