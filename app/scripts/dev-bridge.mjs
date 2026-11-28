// Browser-dev stand-in for the Tauri Rust bridge: spawns the Python core and relays its
// JSON lines over a WebSocket. The real app does the same job in src-tauri/src/lib.rs.
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { WebSocketServer } from "ws";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const port = Number(process.env.BRIDGE_PORT ?? 8765);
const python = process.env.PYTHON ?? (process.platform === "win32" ? "python" : "python3");
const wss = new WebSocketServer({ host: "127.0.0.1", port });

wss.on("connection", (socket) => {
  const child = spawn(python, ["-m", "neopod_companion", "serve"], {
    cwd: root,
    env: { ...process.env, PYTHONPATH: root },
    stdio: ["pipe", "pipe", "inherit"],
  });
  createInterface({ input: child.stdout }).on("line", (line) => {
    if (socket.readyState === socket.OPEN) socket.send(line);
  });
  socket.on("message", (data) => child.stdin.write(data.toString() + "\n"));
  socket.on("close", () => child.kill());
  child.on("exit", () => socket.close());
});
console.log(`bridge listening on ws://127.0.0.1:${port}`);
