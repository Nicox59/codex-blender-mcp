import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
export const pluginRoot = path.resolve(__dirname, "..");
const bridgeScriptPath = path.join(pluginRoot, "scripts", "blender_bridge.py");
const defaultTimeoutMs = Number.parseInt(process.env.BLENDER_TIMEOUT_MS ?? "180000", 10);

let blenderExecutablePromise;

function fileExists(targetPath) {
  return fs
    .access(targetPath)
    .then(() => true)
    .catch(() => false);
}

function normalizeUserPath(rawPath) {
  if (!rawPath) {
    return rawPath;
  }
  return path.resolve(rawPath);
}

async function runProcess(command, args, timeoutMs = defaultTimeoutMs) {
  return await new Promise((resolve, reject) => {
    const child = spawn(command, args, {
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });

    let stdout = "";
    let stderr = "";
    let finished = false;

    const timer = setTimeout(() => {
      if (finished) {
        return;
      }
      child.kill("SIGTERM");
      reject(new Error(`Proceso excedio el timeout de ${timeoutMs} ms.`));
    }, timeoutMs);

    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
    });
    child.on("error", (error) => {
      clearTimeout(timer);
      reject(error);
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      finished = true;
      resolve({ code, stdout, stderr });
    });
  });
}

async function findBlenderOnPath() {
  const command = process.platform === "win32" ? "where" : "which";
  const executable = process.platform === "win32" ? "blender.exe" : "blender";
  try {
    const { code, stdout } = await runProcess(command, [executable], 15000);
    if (code !== 0) {
      return null;
    }
    const firstLine = stdout
      .split(/\r?\n/)
      .map((line) => line.trim())
      .find(Boolean);
    return firstLine ?? null;
  } catch {
    return null;
  }
}

async function findWindowsBlender() {
  const candidates = [];
  const envCandidate = process.env.BLENDER_PATH;
  if (envCandidate) {
    candidates.push(normalizeUserPath(envCandidate));
  }

  const detected = await findBlenderOnPath();
  if (detected) {
    candidates.push(detected);
  }

  const rootDir = "C:\\Program Files\\Blender Foundation";
  if (await fileExists(rootDir)) {
    const entries = await fs.readdir(rootDir, { withFileTypes: true });
    const blenderDirs = entries
      .filter((entry) => entry.isDirectory() && entry.name.startsWith("Blender "))
      .map((entry) => path.join(rootDir, entry.name, "blender.exe"))
      .reverse();
    candidates.push(...blenderDirs);
  }

  for (const candidate of candidates) {
    if (candidate && (await fileExists(candidate))) {
      return candidate;
    }
  }

  return null;
}

async function findPosixBlender() {
  const candidates = [];
  const envCandidate = process.env.BLENDER_PATH;
  if (envCandidate) {
    candidates.push(envCandidate);
  }
  const detected = await findBlenderOnPath();
  if (detected) {
    candidates.push(detected);
  }

  if (process.platform === "darwin") {
    candidates.push("/Applications/Blender.app/Contents/MacOS/Blender");
  }

  candidates.push("/usr/bin/blender", "/usr/local/bin/blender");

  for (const candidate of candidates) {
    if (candidate && (await fileExists(candidate))) {
      return candidate;
    }
  }

  return null;
}

export async function detectBlenderExecutable() {
  if (!blenderExecutablePromise) {
    blenderExecutablePromise = (async () => {
      const resolved =
        process.platform === "win32"
          ? await findWindowsBlender()
          : await findPosixBlender();

      if (!resolved) {
        throw new Error(
          "No pude encontrar Blender. Define BLENDER_PATH o instala Blender en una ruta standard.",
        );
      }

      return resolved;
    })();
  }

  return await blenderExecutablePromise;
}

function normalizeBridgeArgs(args = {}) {
  const normalized = { ...args };
  for (const key of ["blendFile", "savePath", "inputPath", "outputPath"]) {
    if (typeof normalized[key] === "string" && normalized[key].trim()) {
      normalized[key] = normalizeUserPath(normalized[key]);
    }
  }
  return normalized;
}

function buildBlenderCliArgs(normalizedArgs, requestPath, responsePath) {
  const cliArgs = ["--background"];
  if (normalizedArgs.blendFile) {
    cliArgs.push(normalizedArgs.blendFile);
  }
  cliArgs.push("--python-exit-code", "1", "--python", bridgeScriptPath, "--", requestPath, responsePath);
  return cliArgs;
}

export async function runBridgeAction(action, args = {}, options = {}) {
  const normalizedArgs = normalizeBridgeArgs(args);
  const blenderExecutable = await detectBlenderExecutable();

  if (normalizedArgs.blendFile && !(await fileExists(normalizedArgs.blendFile))) {
    throw new Error(`No existe el archivo .blend: ${normalizedArgs.blendFile}`);
  }

  const tempDir = await fs.mkdtemp(path.join(os.tmpdir(), "codex-blender-mcp-"));
  const requestPath = path.join(tempDir, "request.json");
  const responsePath = path.join(tempDir, "response.json");
  const timeoutMs = options.timeoutMs ?? defaultTimeoutMs;

  try {
    await fs.writeFile(
      requestPath,
      JSON.stringify(
        {
          action,
          args: normalizedArgs,
        },
        null,
        2,
      ),
      "utf8",
    );

    const cliArgs = buildBlenderCliArgs(normalizedArgs, requestPath, responsePath);
    const { code, stdout, stderr } = await runProcess(blenderExecutable, cliArgs, timeoutMs);

    const rawResponse = await fs.readFile(responsePath, "utf8").catch(() => null);
    if (!rawResponse) {
      const details = [stdout.trim(), stderr.trim()].filter(Boolean).join("\n");
      throw new Error(
        `Blender no devolvio respuesta estructurada para '${action}'. Exit code: ${code}.${details ? `\n${details}` : ""}`,
      );
    }

    const payload = JSON.parse(rawResponse);
    if (!payload.ok) {
      const detailText = payload.details ? `\n${JSON.stringify(payload.details, null, 2)}` : "";
      throw new Error(`${payload.error ?? "Operacion fallida en Blender."}${detailText}`);
    }

    return {
      ...payload,
      blenderExecutable,
      stdout: stdout.trim() || null,
      stderr: stderr.trim() || null,
    };
  } finally {
    await fs.rm(tempDir, { recursive: true, force: true }).catch(() => {});
  }
}
