"use strict";

const fs = require("node:fs/promises");
const path = require("node:path");
const crypto = require("node:crypto");
const { promisify } = require("node:util");
const derive = promisify(crypto.scrypt);
const MAX = 256 * 1024 * 1024;
const FORMAT = "mikrotik-desktop-backup-1";

function profiles(value) {
  if (!Array.isArray(value) || value.length > 30) throw new Error("Invalid router profiles");
  return value.map(({host, port, username, ca = ""}) => {
    if (typeof host !== "string" || !/^[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}$/.test(host) ||
        !Number.isInteger(port) || port < 1 || port > 65535 ||
        typeof username !== "string" || username.length > 255 ||
        typeof ca !== "string" || ca.length > 65536) throw new Error("Invalid router profile");
    // Export only certificate blocks. A combined PEM may contain a private key.
    const certificates = ca.match(/-----BEGIN CERTIFICATE-----[\s\S]*?-----END CERTIFICATE-----/g) || [];
    return {host, port, username, ca: certificates.join("\n")};
  });
}

async function encode(payload, password) {
  const plain = Buffer.from(JSON.stringify(payload));
  if (!password) return JSON.stringify({format: FORMAT, payload});
  const salt = crypto.randomBytes(16);
  const iv = crypto.randomBytes(12);
  const cipher = crypto.createCipheriv("aes-256-gcm", await derive(password, salt, 32), iv);
  const body = Buffer.concat([cipher.update(plain), cipher.final()]);
  return JSON.stringify({format: FORMAT, salt: salt.toString("hex"), iv: iv.toString("hex"),
    tag: cipher.getAuthTag().toString("hex"), body: body.toString("base64")});
}

async function decode(file, password) {
  const stat = await fs.stat(file);
  if (!stat.isFile() || stat.size > MAX) throw new Error("Unsupported archive size");
  const archive = JSON.parse(await fs.readFile(file, "utf8"));
  if (archive.format !== FORMAT) throw new Error("Unsupported archive format");
  let payload = archive.payload;
  if (archive.body) {
    if (!password || !/^[a-f0-9]{32}$/.test(archive.salt) ||
        !/^[a-f0-9]{24}$/.test(archive.iv) || !/^[a-f0-9]{32}$/.test(archive.tag)) {
      throw new Error("Encrypted backup requires its password");
    }
    try {
      const decipher = crypto.createDecipheriv("aes-256-gcm",
        await derive(password, Buffer.from(archive.salt, "hex"), 32), Buffer.from(archive.iv, "hex"));
      decipher.setAuthTag(Buffer.from(archive.tag, "hex"));
      payload = JSON.parse(Buffer.concat([
        decipher.update(Buffer.from(archive.body, "base64")), decipher.final(),
      ]).toString("utf8"));
    } catch {
      throw new Error("Incorrect backup password or damaged archive");
    }
  }
  if (payload?.scope !== "demo" || typeof payload.sqlite !== "string") {
    throw new Error("This archive is incompatible with the demo database");
  }
  return {sqlite: Buffer.from(payload.sqlite, "base64"), profiles: profiles(payload.profiles),
    preferences: preferences(payload.preferences)};
}

function preferences(value) {
  const frequency = value?.frequency ?? "off";
  const retention = value?.retention ?? 30;
  if (!["off", "daily", "weekly", "monthly"].includes(frequency) ||
      !Number.isInteger(retention) || retention < 1 || retention > 365) {
    throw new Error("Invalid backup schedule");
  }
  return {frequency, retention};
}

function createBackupManager({native = (_, en) => en, directory, dialog, shell, window, worker, pause, resume, exportProfiles}) {
  const database = path.join(directory, "desktop-demo.sqlite3");
  const stateFile = path.join(directory, "backup-settings.json");
  const imported = path.join(directory, "portable-routers.json");
  const defaults = {frequency: "off", retention: 30, destination: path.join(directory, "backups")};
  const read = async () => ({...defaults, ...JSON.parse(await fs.readFile(stateFile, "utf8")
    .catch((error) => { if (error.code === "ENOENT") return "{}"; throw error; }))});
  async function write(file, value) {
    const temporary = file + "." + crypto.randomUUID();
    try {
      await fs.writeFile(temporary, JSON.stringify(value), {mode: 0o600, flag: "wx"});
      await fs.rename(temporary, file);
    } finally { await fs.rm(temporary, {force: true}); }
  }
  let busy = false;
  async function exclusive(operation) {
    if (busy) throw new Error("Database maintenance is already running");
    busy = true;
    try { return await operation(); } finally { busy = false; }
  }
  async function backup(file, password, settings, automatic = false) {
    const temp = await fs.mkdtemp(path.join(directory, ".snapshot-"));
    try {
      const copy = path.join(temp, "snapshot.sqlite3");
      await worker("snapshot", {destination: copy});
      const stat = await fs.stat(copy);
      if (stat.size > MAX / 2) throw new Error("Database exceeds backup size limit");
      const data = await encode({scope: "demo", sqlite: (await fs.readFile(copy)).toString("base64"),
        profiles: profiles(await exportProfiles()), preferences: preferences(settings)}, password);
      if (Buffer.byteLength(data) > MAX) throw new Error("Backup exceeds archive size limit");
      const temporary = path.join(path.dirname(file), ".hotspot-" + crypto.randomUUID());
      try {
        await fs.writeFile(temporary, data, {mode: 0o600, flag: "wx"});
        // Never overwrite an existing file, including the live database.
        await fs.link(temporary, file);
      } finally { await fs.rm(temporary, {force: true}); }
      const now = new Date().toISOString();
      await write(stateFile, {...settings, lastBackup: now, ...(automatic ? {
        lastAutomatic: now, automaticFiles: [...(settings.automaticFiles || []), file],
      } : {})});
    } finally { await fs.rm(temp, {recursive: true, force: true}); }
  }
  return {
    busy: () => busy,
    async automatic() {
      if (busy) return;
      return exclusive(async () => {
        const settings = await read();
        const days = {daily: 1, weekly: 7, monthly: 30}[settings.frequency];
        if (!days || Date.now() - Date.parse(settings.lastAutomatic || "1970-01-01") < days * 86400000) return;
        await fs.mkdir(settings.destination, {recursive: true});
        const name = "hotspot-auto-" + new Date().toISOString().replaceAll(":", "-") + "-" + crypto.randomUUID() + ".mhbackup";
        await backup(path.join(settings.destination, name), "", settings, true);
        const updated = await read();
        const files = updated.automaticFiles.filter((file) => path.dirname(file) === settings.destination &&
          /^hotspot-auto-\d{4}-[\dTZ.\-]+-[a-f0-9-]{36}\.mhbackup$/.test(path.basename(file))).sort().reverse();
        for (const file of files.slice(settings.retention)) await fs.rm(file, {force: true});
        await write(stateFile, {...updated, automaticFiles: updated.automaticFiles.filter(
          (file) => !files.slice(settings.retention).includes(file))});
      });
    },
    async handle(action, value) {
      if (action === "folder") return shell.openPath(directory);
      return exclusive(async () => {
        const settings = await read();
        if (action === "info") {
          const stat = await fs.stat(database);
          const wal = await fs.stat(database + "-wal").catch(() => null);
          const {frequency, retention, destination, lastBackup} = settings;
          return {frequency, retention, destination, lastBackup, database, size: stat.size + (wal?.size ?? 0),
            schema: (await worker("info", {})).schema};
        }
        if (action === "destination") {
          const chosen = await dialog.showOpenDialog(window(), {properties: ["openDirectory", "createDirectory"]});
          if (!chosen.canceled) await write(stateFile, {...settings, destination: chosen.filePaths[0]});
          return;
        }
        if (action === "configure") {
          await write(stateFile, {...settings, ...preferences(value)});
          return;
        }
        if (!["backup", "restore"].includes(action) || typeof value !== "string" || value.length > 1024) {
          throw new Error("Invalid database action");
        }
        const filters = [{name: native("نسخه پشتیبان قابل انتقال", "HotSpot portable backup"), extensions: ["mhbackup"]}];
        if (action === "backup") {
          if (settings.destination === defaults.destination) await fs.mkdir(settings.destination, {recursive: true});
          const chosen = await dialog.showSaveDialog(window(), {defaultPath: path.join(settings.destination,
            "hotspot-" + new Date().toISOString().replaceAll(":", "-") + ".mhbackup"), filters});
          if (!chosen.canceled) await backup(chosen.filePath, value, settings);
          return;
        }
        const chosen = await dialog.showOpenDialog(window(), {filters, properties: ["openFile"]});
        if (chosen.canceled) return;
        const archive = await decode(chosen.filePaths[0], value);
        const temporary = await fs.mkdtemp(path.join(directory, ".restore-"));
        let paused = false;
        try {
          const source = path.join(temporary, "candidate.sqlite3");
          await fs.writeFile(source, archive.sqlite, {mode: 0o600});
          await worker("validate", {source});
          const confirmation = await dialog.showMessageBox(window(), {type: "warning",
            buttons: [native("لغو","Cancel"), native("بازیابی","Restore")], defaultId: 0, cancelId: 0,
            message: native("پایگاه آزمایشی جایگزین و نمایه‌های بدون رمز وارد شوند؟", "Replace demo data and import profiles without passwords?"),
            detail: "The application will restart its local backend. RouterOS is unaffected."});
          if (confirmation.response !== 1) return;
          paused = true;
          await pause();
          const safety = path.join(directory, "before-restore-" + crypto.randomUUID() + ".sqlite3");
          const previousProfiles = JSON.parse(await fs.readFile(imported, "utf8")
            .catch((error) => { if (error.code === "ENOENT") return "[]"; throw error; }));
          await worker("restore", {source, safety});
          try {
            await write(imported, archive.profiles);
            await write(stateFile, {...settings, ...archive.preferences});
          } catch (error) {
            await worker("restore", {source: safety, safety: path.join(temporary, "failed.sqlite3")});
            await write(imported, previousProfiles);
            throw error;
          }
        } finally {
          try { await fs.rm(temporary, {recursive: true, force: true}); }
          finally { if (paused) resume(); }
        }
      });
    },
  };
}

module.exports = { createBackupManager, encode, decode, profiles };
