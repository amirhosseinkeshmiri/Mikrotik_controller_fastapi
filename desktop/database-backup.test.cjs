const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const {encode, decode, profiles} = require("./database-backup.cjs");

test("authenticated portable archive round trips without router credentials", async () => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), "hotspot-archive-"));
  try {
    const file = path.join(directory, "test.mhbackup");
    const profile = {host: "router.example", port: 443, username: "test",
      password: "private-password", ca: "-----BEGIN PRIVATE KEY-----\nprivate-key\n-----END PRIVATE KEY-----"};
    const portable = profiles([profile]);
    assert.deepEqual(portable, [{host: "router.example", port: 443, username: "test", ca: ""}]);
    const input = {scope: "demo", sqlite: Buffer.from("data").toString("base64"), profiles: portable};
    const encrypted = await encode(input, "transfer-passphrase");
    assert.doesNotMatch(encrypted, /router\.example|transfer-passphrase/);
    await fs.writeFile(file, encrypted);
    await assert.rejects(decode(file, "wrong"), /Incorrect/);
    assert.deepEqual(await decode(file, "transfer-passphrase"), {
      sqlite: Buffer.from("data"), profiles: portable, preferences: {frequency: "off", retention: 30},
    });
    await fs.writeFile(file, await encode({...input, scope: "real"}, ""));
    await assert.rejects(decode(file, ""), /incompatible/);
  } finally { await fs.rm(directory, {recursive: true, force: true}); }
});
