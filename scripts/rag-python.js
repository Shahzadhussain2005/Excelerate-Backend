#!/usr/bin/env node
/**
 * Prefer Desktop pastpaper_rag .venv (already has embeddings deps),
 * then backend pastpaper_rag/.venv, then system python.
 * Loads excelerate-backend/.env into the child env (GROQ_API_KEY, etc.).
 */
import { existsSync, readFileSync } from "node:fs";
import { spawn } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const desktopVenv = path.join(root, "..", "pastpaper_rag", ".venv");
const localVenv = path.join(root, "pastpaper_rag", ".venv");

function pythonBin(venvDir) {
  const win = path.join(venvDir, "Scripts", "python.exe");
  const unix = path.join(venvDir, "bin", "python");
  if (existsSync(win)) return win;
  if (existsSync(unix)) return unix;
  return null;
}

function loadEnvFile(filePath, target) {
  if (!existsSync(filePath)) return;
  const text = readFileSync(filePath, "utf8");
  for (const line of text.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const eq = trimmed.indexOf("=");
    if (eq <= 0) continue;
    const key = trimmed.slice(0, eq).trim();
    let val = trimmed.slice(eq + 1).trim();
    if (
      (val.startsWith('"') && val.endsWith('"')) ||
      (val.startsWith("'") && val.endsWith("'"))
    ) {
      val = val.slice(1, -1);
    }
    if (target[key] === undefined) target[key] = val;
  }
}

const py =
  pythonBin(desktopVenv) ||
  pythonBin(localVenv) ||
  (process.platform === "win32" ? "python" : "python3");

const env = { ...process.env };
loadEnvFile(path.join(root, ".env"), env);
loadEnvFile(path.join(root, "pastpaper_rag", ".env"), env);

const args = process.argv.slice(2);
const child = spawn(py, args, {
  cwd: root,
  stdio: "inherit",
  env,
  shell: false
});

child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  process.exit(code ?? 1);
});
