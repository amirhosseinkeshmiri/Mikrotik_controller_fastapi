"use strict";

const { app, BrowserWindow, dialog, session } = require("electron");
const { spawn } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const { join } = require("node:path");
const { createInterface } = require("node:readline");

let child;
let window;
let quitting = false;
let stopped = false;
let failures = 0;
const partition = "desktop-demo";

function launch() {
  const token = randomBytes(32).toString("hex");
  const repo = join(__dirname, "..");
  const command = app.isPackaged
    ? join(process.resourcesPath, "backend", "hotspot-backend.exe")
    : process.env.DESKTOP_PYTHON || (process.platform === "win32" ? "python" : "python3");
  const args = app.isPackaged ? [] : ["-m", "app.desktop_entry"];
  const proc = spawn(command, args, {
    cwd: app.isPackaged ? process.resourcesPath : join(repo, "backend"),
    windowsHide: true,
    stdio: ["pipe", "pipe", "pipe"],
  });
  child = proc;
  proc.stderr.resume();
  proc.stdin.on("error", () => {});

  let origin;
  let failed = false;
  const lines = createInterface({ input: proc.stdout });
  const timer = setTimeout(fail, 25000);

  function fail() {
    if (failed || quitting) return;
    failed = true;
    clearTimeout(timer);
    if (window && !window.isDestroyed()) window.hide();
    proc.kill();
  }

  proc.once("error", fail);
  proc.once("close", () => {
    clearTimeout(timer);
    if (child === proc) child = undefined;
    if (quitting) return;
    if (window && !window.isDestroyed()) window.hide();
    failures += 1;
    if (failures <= 2) {
      setTimeout(() => { if (!quitting) launch(); }, failures * 500);
    } else {
      dialog.showErrorBox("MikroTik HotSpot Manager", "The local demo backend stopped. Restart the application to retry.");
      app.quit();
    }
  });

  const browserSession = session.fromPartition(partition);
  browserSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  browserSession.setPermissionCheckHandler(() => false);
  browserSession.webRequest.onBeforeSendHeaders((details, callback) => {
    const url = new URL(details.url);
    const trusted = origin && url.origin === origin;
    if (!trusted) return callback({ cancel: true });
    const headers = details.requestHeaders;
    if (url.pathname.startsWith("/api/")) headers["X-Desktop-Launch"] = token;
    callback({ requestHeaders: headers });
  });

  lines.on("line", async (line) => {
    try {
      const message = JSON.parse(line);
      if (message.event === "error") return fail();
      if (failed || quitting || origin || message.event !== "ready") return;
      if (!Number.isInteger(message.port) || message.port < 1 || message.port > 65535) return fail();
      origin = `http://127.0.0.1:${message.port}`;
      const ready = await fetch(`${origin}/api/local-ready`, {
        headers: { "X-Desktop-Launch": token },
        redirect: "error",
        signal: AbortSignal.timeout(3000),
      });
      if (!ready.ok) return fail();
      if (quitting || failed || child !== proc) return;
      if (!window || window.isDestroyed()) {
        window = new BrowserWindow({
          width: 1200, height: 800, show: false, title: "MikroTik HotSpot Manager (Demo)",
          webPreferences: {
            partition, preload: join(__dirname, "preload.cjs"),
            sandbox: true, contextIsolation: true, nodeIntegration: false,
          },
        });
        window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
        const restrict = (event, url) => {
          if (new URL(url).origin !== window.desktopOrigin) event.preventDefault();
        };
        window.webContents.on("will-navigate", restrict);
        window.webContents.on("will-redirect", restrict);
        window.webContents.on("render-process-gone", () => {
          if (!quitting) child?.kill();
        });
      }
      window.desktopOrigin = origin;
      await window.loadURL(origin);
      if (!quitting && !failed) window.show();
      clearTimeout(timer);
    } catch {
      fail();
    }
  });

  proc.stdin.write(JSON.stringify({
    token,
    data: join(app.getPath("userData"), "demo-data"),
    frontend: app.isPackaged ? join(process.resourcesPath, "frontend") : join(repo, "frontend", "out"),
  }) + "\n");
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!window || window.isDestroyed()) return;
    if (window.isMinimized()) window.restore();
    window.focus();
  });
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", (event) => {
    if (stopped || !child) return;
    event.preventDefault();
    if (quitting) return;
    quitting = true;
    const proc = child;
    const timer = setTimeout(() => proc.kill("SIGKILL"), 6500);
    proc.once("close", () => {
      clearTimeout(timer);
      stopped = true;
      app.quit();
    });
    proc.stdin.end("shutdown\n");
  });
  app.whenReady().then(launch);
}
