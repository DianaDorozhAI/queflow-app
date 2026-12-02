const { spawnSync } = require("node:child_process");
const path = require("node:path");

const web = path.resolve(__dirname, "../web");
const output = path.join(__dirname, "dist", "web");
const options = { cwd: web, stdio: "inherit" };

function run(script, args = [], overrides = {}) {
  const result = spawnSync(process.execPath, [path.join(web, script), ...args], {
    ...options,
    ...overrides,
  });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

run("node_modules/typescript/bin/tsc", ["-b"]);
const env = { ...process.env, VITE_API_BASE_URL: "/api", VITE_RECOVERY_NOTICE: "" };
run("node_modules/vite/bin/vite.js", ["build", "--mode", "desktop", "--outDir", output, "--emptyOutDir"], { env });
