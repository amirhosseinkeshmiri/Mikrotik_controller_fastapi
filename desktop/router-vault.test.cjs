const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { routerVault } = require("./router-vault.cjs");

test("vault writes only the encrypted result and omits passwords from lists", () => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "router-vault-"));
  let original;
  try {
    const vault = routerVault(directory, {
      isEncryptionAvailable: () => true,
      encryptString: (value) => { original = value; return Buffer.from("sealed"); },
      decryptString: () => original,
    }, "win32");
    const profile = { host: "lab", port: 443, username: "reader", password: "example", ca: "" };
    vault.save(profile);
    assert.equal(fs.readFileSync(path.join(directory, "router-vault"), "utf8"), "sealed");
    assert.deepEqual(vault.list(), [{ host: "lab", port: 443, username: "reader" }]);
    assert.deepEqual(vault.load(0), profile);
    assert.throws(() => routerVault(directory, {
      isEncryptionAvailable: () => true, getSelectedStorageBackend: () => "basic_text",
    }, "linux").save(profile), /Secure storage unavailable/);
  } finally {
    fs.rmSync(directory, { recursive: true });
  }
});
