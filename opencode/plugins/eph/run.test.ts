import assert from "node:assert/strict";
import {
  mkdir,
  mkdtemp,
  readFile,
  rm,
  stat,
  writeFile,
} from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { test, type TestContext } from "node:test";
import plugin, { sessionArgs } from "./index.ts";
import { run } from "./run.ts";

const limit = 32 * 1024;

async function workspace(t: TestContext, launcher?: string): Promise<string> {
  await mkdir("/tmp/opencode", { recursive: true });
  const cwd = await mkdtemp("/tmp/opencode/eph-test-");
  if (launcher) {
    t.after(async () => {
      const args = sessionArgs({ action: "destroy", id: "test" });
      const result = await run(
        launcher,
        args,
        cwd,
        new AbortController().signal,
      );
      assert.equal(result.output.exitCode, 0, result.output.output);
    });
  }
  t.after(() => rm(cwd, { recursive: true, force: true }));
  return cwd;
}

test("passes literal argv with the trusted cwd and noninteractive stdin", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(
    script,
    `
    import { isatty } from "node:tty";
    process.stdin.resume();
    process.stdin.on("end", () => {
      console.log(JSON.stringify({ args: process.argv.slice(2), cwd: process.cwd(),
        tty: isatty(0) || isatty(1) || isatty(2), path: process.env.PATH, home: process.env.HOME }));
      console.error("diagnostic");
      process.exitCode = 7;
    });
  `,
  );
  const args = ["has spaces", "", "$(echo unsafe); /tmp/example", "--flag"];
  const result = await run(
    process.execPath,
    [script, ...args],
    cwd,
    new AbortController().signal,
  );
  assert.equal(
    result.output.output,
    `${JSON.stringify({ args, cwd, tty: false, path: process.env.PATH, home: process.env.HOME })}\ndiagnostic\n`,
  );
  assert.equal(result.output.exitCode, 7);
  assert.equal(result.metadata.exit, 7);
  assert.deepEqual(result.content, [
    { type: "text", text: `${result.output.output}Exit code: 7` },
  ]);
});

test("can reopen /dev/stdin and read EOF", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(
    script,
    `
    import { readFileSync } from "node:fs";
    process.stdout.write(readFileSync("/dev/stdin"));
  `,
  );
  const result = await run(
    process.execPath,
    [script],
    cwd,
    new AbortController().signal,
  );
  assert.deepEqual(result.output, { output: "(no output)", exitCode: 0 });
});

test("captures stdout and stderr in write order without adding separators", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(
    script,
    `
    import { writeSync } from "node:fs";
    writeSync(2, "first\\n");
    writeSync(1, "second");
    writeSync(2, " third");
  `,
  );
  const result = await run(
    process.execPath,
    [script],
    cwd,
    new AbortController().signal,
  );
  assert.deepEqual(result.output, {
    output: "first\nsecond third",
    exitCode: 0,
  });
  assert.deepEqual(result.content, [
    { type: "text", text: "first\nsecond third" },
  ]);
});

function outputLog(
  t: TestContext,
  result: Awaited<ReturnType<typeof run>>,
): string {
  const path = result.output.outputPath;
  assert.ok(path);
  assert.equal(result.metadata.outputPath, path);
  t.after(() => rm(dirname(path), { recursive: true, force: true }));
  return path;
}

test("saves long successful output in full without an inline preview", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(
    script,
    `process.stderr.write("x".repeat(${limit / 2})); process.stdout.write("y".repeat(250000));`,
  );
  const result = await run(
    process.execPath,
    [script],
    cwd,
    new AbortController().signal,
  );
  const path = outputLog(t, result);
  assert.deepEqual(result.content, [
    {
      type: "text",
      text: `Output was too long to show inline. Use the read tool to inspect the full output: ${path}`,
    },
  ]);
  assert.equal((await stat(path)).mode & 0o777, 0o600);
  assert.equal(
    await readFile(path, "utf8"),
    "x".repeat(limit / 2) + "y".repeat(250000),
  );
});

test("uses a log for many short lines and includes only the last 20 lines on failure", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  const lines = Array.from({ length: 2001 }, (_, index) => `line ${index}`);
  const text = lines.join("\n") + "\n";
  await writeFile(
    script,
    `process.stderr.write(${JSON.stringify(text)}); process.exitCode = 7;`,
  );
  const result = await run(
    process.execPath,
    [script],
    cwd,
    new AbortController().signal,
  );
  const path = outputLog(t, result);
  assert.equal(
    result.output.output,
    `Output was too long to show inline. Use the read tool to inspect the full output: ${path}\n\nTail of output:\n${lines.slice(-20).join("\n")}`,
  );
  assert.deepEqual(result.content, [
    { type: "text", text: `${result.output.output}\nExit code: 7` },
  ]);
  assert.equal(await readFile(path, "utf8"), text);
});

test("bounds the failure tail by bytes even without newlines", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(
    script,
    `process.stderr.write("x".repeat(${limit}) + "🙂".repeat(511) + "end"); process.exitCode = 1;`,
  );
  const result = await run(
    process.execPath,
    [script],
    cwd,
    new AbortController().signal,
  );
  outputLog(t, result);
  assert.equal(
    result.output.output.split("\n").at(-1),
    "x" + "🙂".repeat(511) + "end",
  );
});

test("reports signal termination separately from the transcript", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(script, `process.kill(process.pid, "SIGTERM");`);
  const result = await run(
    process.execPath,
    [script],
    cwd,
    new AbortController().signal,
  );
  assert.deepEqual(result.output, {
    output: "(no output)",
    exitCode: null,
    signal: "SIGTERM",
  });
  assert.deepEqual(result.metadata, { signal: "SIGTERM" });
  assert.deepEqual(result.content, [
    { type: "text", text: "(no output)\nExit code: 143 (SIGTERM)" },
  ]);
});

test("a quiet command stays cancellable past five minutes even with stalled progress", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(script, `setInterval(() => {}, 60000);`);
  const controller = new AbortController();
  t.after(() => controller.abort());
  t.mock.timers.enable({ apis: ["setTimeout", "setInterval"] });
  const updates: string[] = [];
  const task = run(
    process.execPath,
    [script],
    cwd,
    controller.signal,
    (update) => {
      updates.push(update.status);
      return new Promise<void>(() => {});
    },
  );
  await t.waitFor(() => {
    t.mock.timers.tick(2000);
    assert.match(updates[0] ?? "", /no output yet/);
  });
  t.mock.timers.tick(5 * 60 * 1000);
  assert.equal(updates.length, 1);
  controller.abort();
  await assert.rejects(task, /eph cancelled/);
});

test("previews the latest line without changing captured output or relying on progress delivery", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  const output = "start\n10%\r\x1b[32mCompiling 🙂\x1b[0m\n";
  await writeFile(
    script,
    `
    import { existsSync, writeSync } from "node:fs";
    writeSync(1, "start\\n10%\\r");
    writeSync(2, "\\x1b[32mCompiling 🙂\\x1b[0m\\n");
    const timer = setInterval(() => {
      if (existsSync("finish")) clearInterval(timer);
    }, 10);
  `,
  );
  const controller = new AbortController();
  t.after(() => controller.abort());
  t.mock.timers.enable({ apis: ["setInterval"] });
  const previews: string[] = [];
  const task = run(
    process.execPath,
    [script],
    cwd,
    controller.signal,
    async (update) => {
      previews.push(update.output);
      throw new Error("client disconnected");
    },
  );
  await t.waitFor(() => {
    t.mock.timers.tick(2000);
    assert.equal(previews.at(-1), "Compiling 🙂");
  });
  await writeFile(join(cwd, "finish"), "");
  assert.deepEqual((await task).output, { output, exitCode: 0 });
  const count = previews.length;
  t.mock.timers.tick(2000);
  assert.equal(previews.length, count);
});

test("fails closed on launcher startup errors", async (t) => {
  const cwd = await workspace(t);
  const missing = join(cwd, "missing");
  const result = await run(
    missing,
    ["anything"],
    cwd,
    new AbortController().signal,
  );
  assert.equal(result.output.exitCode, 127);
  assert.ok(result.output.output.includes(missing));
});

test("maps session actions to literal launcher arguments", () => {
  const argv = ["printf", "--", "a b", "", "$(literal)"];
  assert.deepEqual(sessionArgs({ action: "use", id: "list", argv }), [
    "session",
    "use",
    "list",
    "--",
    ...argv,
  ]);
  assert.deepEqual(sessionArgs({ action: "list" }), ["session", "list"]);
  for (const action of ["reset", "destroy"]) {
    assert.deepEqual(sessionArgs({ action, id: "a" }), [
      "session",
      action,
      "a",
    ]);
    assert.throws(() => sessionArgs({ action, id: "a", argv }));
  }
  assert.throws(() => sessionArgs({ action: "list", id: "a" }));
  assert.throws(() => sessionArgs({ action: "use", argv }));
  assert.throws(() => sessionArgs({ action: "use", id: "../a", argv }));
  assert.throws(() => sessionArgs({ action: "use", id: "a" }));
});

test("validates argv and enforces the eph permission before launch", async () => {
  type PluginContext = Parameters<typeof plugin.setup>[0];
  type Editor = Parameters<
    Parameters<PluginContext["tool"]["transform"]>[0]
  >[0];
  type Tool = Parameters<Editor["add"]>[0];
  const tools: Tool[] = [];
  const checks: Parameters<PluginContext["permission"]["assert"]>[0][] = [];
  await plugin.setup({
    location: { directory: process.cwd() },
    tool: {
      async transform(register) {
        register({
          add(definition) {
            tools.push(definition);
          },
        });
      },
    },
    permission: {
      async assert(check) {
        checks.push(check);
        throw new Error("permission denied");
      },
    },
  });
  assert.equal(tools.length, 1);
  const [tool] = tools;
  assert.ok(tool);
  const context = {
    signal: new AbortController().signal,
    progress: async () => {},
    agent: "build",
    sessionID: "s",
    messageID: "m",
    id: "c",
  };
  assert.equal(tool.options.permission, "eph");
  const use = { action: "use", id: "test" };
  await assert.rejects(tool.execute({ argv: ["pwd"] }, context), /action/);
  await assert.rejects(
    tool.execute({ ...use, argv: ["printf", "invalid\0"] }, context),
    /without NUL bytes/,
  );
  assert.equal(checks.length, 0);
  await assert.rejects(
    tool.execute({ ...use, argv: ["pwd"] }, context),
    /permission denied/,
  );
  assert.equal(checks.length, 1);
  assert.equal(checks[0]?.action, "eph");
  assert.equal(checks[0]?.sessionID, "s");
  // Neither the former argument count nor byte cap should block permission checks.
  await assert.rejects(
    tool.execute(
      { ...use, argv: ["printf", ...Array(150).fill("x")] },
      context,
    ),
    /permission denied/,
  );
  assert.equal(checks.length, 2);
  await assert.rejects(
    tool.execute({ ...use, argv: ["printf", "x".repeat(40 * 1024)] }, context),
    /permission denied/,
  );
  assert.equal(checks.length, 3);
});

test("reports the operating system's argument limit when spawning fails", async (t) => {
  const cwd = await workspace(t);
  await assert.rejects(
    run(
      process.execPath,
      ["x".repeat(2 * 1024 * 1024)],
      cwd,
      new AbortController().signal,
    ),
    /exceed the operating system's exec limits \(E2BIG\)/,
  );
});

const launcher = process.env.EPH_TEST_LAUNCHER;
function packagedSession(executable: string, cwd: string) {
  const signal = new AbortController().signal;
  const id = "test";
  return (argv: string[]) =>
    run(executable, sessionArgs({ action: "use", id, argv }), cwd, signal);
}

test(
  "packaged eph retains workspace writes only in the session",
  { skip: !launcher },
  async (t) => {
    assert.ok(launcher);
    const cwd = await workspace(t, launcher);
    const file = join(cwd, "marker");
    await writeFile(file, "original");
    const use = packagedSession(launcher, cwd);
    const result = await use([
      "/bin/sh",
      "-c",
      "cat /dev/stdin || exit 101; printf '%s' \"$1\" > marker; cat marker",
      "_",
      "literal $()",
    ]);
    assert.deepEqual(result.output, { output: "literal $()", exitCode: 0 });
    assert.deepEqual((await use(["cat", "marker"])).output, result.output);
    assert.equal(await readFile(file, "utf8"), "original");
  },
);

test(
  "packaged eph permits nested user namespaces",
  { skip: !launcher },
  async (t) => {
    assert.ok(launcher);
    const cwd = await workspace(t, launcher);
    const use = packagedSession(launcher, cwd);
    const result = await use([
      "unshare",
      "--user",
      "--",
      "/bin/sh",
      "-c",
      "printf nested",
    ]);
    assert.deepEqual(result.output, { output: "nested", exitCode: 0 });
  },
);

test(
  "packaged eph overlays home and keeps the rest of /tmp private",
  { skip: !launcher },
  async (t) => {
    assert.ok(launcher);
    const cwd = await workspace(t, launcher);
    const home = await mkdtemp(join(homedir(), ".eph-test-"));
    t.after(() => rm(home, { recursive: true, force: true }));
    const marker = join(home, "marker");
    await writeFile(marker, "original");
    const hostTemp = await workspace(t);
    const use = packagedSession(launcher, cwd);
    const result = await use([
      "/bin/sh",
      "-ec",
      `
      case "$1" in "$HOME"/*) ;; *) exit 2;; esac
      test "$(cat "$1")" = original
      printf changed > "$1"
      test "$(cat "$1")" = changed
      rm "$1"
      test ! -e "$1"
      test "$TMPDIR" = /tmp
      test ! -e "$2"
      mkdir "$2"
      touch "$2/sandbox-file"
      awk '$5 == "/" && $6 ~ /^ro(,|$)/ { found = 1 } END { exit !found }' /proc/self/mountinfo
      printf ok
    `,
      "_",
      marker,
      hostTemp,
    ]);
    assert.deepEqual(result.output, { output: "ok", exitCode: 0 });
    assert.equal(await readFile(marker, "utf8"), "original");
    await assert.rejects(readFile(join(hostTemp, "sandbox-file")), {
      code: "ENOENT",
    });
  },
);
