import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";
import plugin from "./index.ts";
import { run } from "./run.ts";

const limit = 16 * 1024;

async function workspace(t: TestContext): Promise<string> {
  await mkdir("/tmp/opencode", { recursive: true });
  const cwd = await mkdtemp("/tmp/opencode/eph-test-");
  t.after(() => rm(cwd, { recursive: true, force: true }));
  return cwd;
}

test("passes literal argv with the trusted cwd and closed piped stdin", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(script, `
    import { isatty } from "node:tty";
    process.stdin.resume();
    process.stdin.on("end", () => {
      console.log(JSON.stringify({ args: process.argv.slice(2), cwd: process.cwd(),
        tty: isatty(0) || isatty(1) || isatty(2), path: process.env.PATH, home: process.env.HOME }));
      console.error("diagnostic");
      process.exitCode = 7;
    });
  `);
  const args = ["has spaces", "", "$(echo unsafe); /tmp/example", "--flag"];
  const result = await run(process.execPath, [script, ...args], cwd, new AbortController().signal);
  assert.equal(
    result,
    `eph exited with code 7\nstdout:\n${JSON.stringify({ args, cwd, tty: false, path: process.env.PATH, home: process.env.HOME })}\n\nstderr:\ndiagnostic\n`,
  );
});

test("drains and bounds both output streams", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(script, `process.stdout.write("x".repeat(250000)); process.stderr.write("y".repeat(250000));`);
  const result = await run(process.execPath, [script], cwd, new AbortController().signal);
  assert.equal(
    result,
    `eph exited with code 0\nstdout:\n${"x".repeat(limit)}\n[output truncated]\nstderr:\n${"y".repeat(limit)}\n[output truncated]`,
  );
});

test("cancels and times out a running child", async (t) => {
  const cwd = await workspace(t);
  const script = join(cwd, "helper.mjs");
  await writeFile(script, `setInterval(() => {}, 60000);`);
  const controller = new AbortController();
  const abortTimer = setTimeout(() => controller.abort(), 100);
  t.after(() => clearTimeout(abortTimer));
  await assert.rejects(run(process.execPath, [script], cwd, controller.signal, 2000), /eph cancelled/);
  await assert.rejects(run(process.execPath, [script], cwd, new AbortController().signal, 100), /eph timed out/);
});

test("fails closed on launcher startup errors", async (t) => {
  const cwd = await workspace(t);
  await assert.rejects(run(join(cwd, "missing"), ["anything"], cwd, new AbortController().signal), { code: "ENOENT" });
});

test("validates argv and enforces the eph permission before launch", async () => {
  type PluginContext = Parameters<typeof plugin.setup>[0];
  type Editor = Parameters<Parameters<PluginContext["tool"]["transform"]>[0]>[0];
  type Tool = Parameters<Editor["add"]>[0];
  const tools: Tool[] = [];
  const checks: Parameters<PluginContext["permission"]["assert"]>[0][] = [];
  await plugin.setup({
    location: { directory: process.cwd() },
    tool: { async transform(register) { register({ add(definition) { tools.push(definition); } }); } },
    permission: { async assert(check) { checks.push(check); throw new Error("permission denied"); } },
  });
  assert.equal(tools.length, 1);
  const [tool] = tools;
  assert.ok(tool);
  const context = { signal: new AbortController().signal, agent: "build", sessionID: "s", messageID: "m", id: "c" };
  assert.equal(tool.options.permission, "eph");
  await assert.rejects(tool.execute({ argv: ["printf", "invalid\0"] }, context), /without NUL bytes/);
  assert.deepEqual(checks, []);
  await assert.rejects(tool.execute({ argv: ["pwd"] }, context), /permission denied/);
  assert.equal(checks.length, 1);
  assert.equal(checks[0]?.action, "eph");
  assert.equal(checks[0]?.sessionID, "s");
});

const launcher = process.env.EPH_TEST_LAUNCHER;
test("packaged eph runs with disposable workspace writes", { skip: !launcher }, async (t) => {
  assert.ok(launcher);
  const cwd = await workspace(t);
  const file = join(cwd, "marker");
  await writeFile(file, "original");
  const result = await run(
    launcher,
    ["/bin/sh", "-c", "read -r line && exit 101; printf '%s' \"$1\" > marker; cat marker", "_", "literal $()"],
    cwd,
    new AbortController().signal,
  );
  assert.equal(result, "eph exited with code 0\nstdout:\nliteral $()\nstderr:\n");
  assert.equal(await readFile(file, "utf8"), "original");
});

test("packaged eph permits nested user namespaces", { skip: !launcher }, async (t) => {
  assert.ok(launcher);
  const cwd = await workspace(t);
  const result = await run(
    launcher,
    ["unshare", "--user", "--", "/bin/sh", "-c", "printf nested"],
    cwd,
    new AbortController().signal,
  );
  assert.equal(result, "eph exited with code 0\nstdout:\nnested\nstderr:\n");
});

test("packaged eph overlays home and keeps the rest of /tmp private", { skip: !launcher }, async (t) => {
  assert.ok(launcher);
  const cwd = await workspace(t);
  const home = await mkdtemp(join(homedir(), ".eph-test-"));
  t.after(() => rm(home, { recursive: true, force: true }));
  const marker = join(home, "marker");
  await writeFile(marker, "original");
  const hostTemp = await workspace(t);
  const result = await run(
    launcher,
    ["/bin/sh", "-ec", `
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
    `, "_", marker, hostTemp],
    cwd,
    new AbortController().signal,
  );
  assert.equal(result, "eph exited with code 0\nstdout:\nok\nstderr:\n");
  assert.equal(await readFile(marker, "utf8"), "original");
  await assert.rejects(readFile(join(hostTemp, "sandbox-file")), { code: "ENOENT" });
});
