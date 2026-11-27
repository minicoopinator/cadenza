// Starts both the Python RPC bridge and Vite dev server in a single terminal.
import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const appDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const bridge = spawn(process.execPath, ["scripts/dev-bridge.mjs"], { cwd: appDir, stdio: "inherit" });
const vite = spawn(process.execPath, ["node_modules/vite/bin/vite.js", ...process.argv.slice(2)], { cwd: appDir, stdio: "inherit" });

let exiting = false;
function shutdown(code = 0) {
  if (exiting) return;
  exiting = true;
  bridge.kill();
  vite.kill();
  process.exit(code);
}

process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));
bridge.on("exit", (code) => shutdown(code ?? 1));
vite.on("exit", (code) => shutdown(code ?? 0));
