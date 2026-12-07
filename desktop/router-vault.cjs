"use strict";

const fs = require("node:fs");
const path = require("node:path");

function routerVault(directory, storage, platform = process.platform) {
  const file = path.join(directory, "router-vault");
  function available() {
    return storage.isEncryptionAvailable() &&
      (platform !== "linux" || !["basic_text", "unknown"].includes(storage.getSelectedStorageBackend()));
  }
  function read() {
    if (!fs.existsSync(file)) return [];
    if (!available()) throw new Error("Secure storage unavailable");
    return JSON.parse(storage.decryptString(fs.readFileSync(file)));
  }
  return {
    list: () => read().map(({ host, port, username }) => ({ host, port, username })),
    load: (index) => read()[index] ?? null,
    save(profile) {
      if (!available()) throw new Error("Secure storage unavailable");
      const entries = read().filter((entry) =>
        entry.host !== profile.host || entry.port !== profile.port || entry.username !== profile.username);
      entries.unshift(profile);
      const temporary = file + ".tmp";
      fs.writeFileSync(temporary, storage.encryptString(JSON.stringify(entries.slice(0, 30))), { mode: 0o600 });
      fs.renameSync(temporary, file);
    },
  };
}

module.exports = { routerVault };
