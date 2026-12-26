const test = require("node:test");
const assert = require("node:assert/strict");
const { adapters } = require("./network.cjs");

test("fresh Ethernet, Wi-Fi, virtual and VPN adapters, without loopback", () => {
  const row = { address: "192.0.2.130", family: "IPv4", cidr: "192.0.2.130/26", netmask: "255.255.255.192" };
  const rows = adapters({ Ethernet: [row], "Wi-Fi": [row], VPN: [{ ...row, cidr:"192.0.2.130/32" }],
    Virtual: [row], loop: [{ ...row, internal: true }] });
  assert.equal(rows.length, 4);
  assert.equal(rows[0].broadcast, "192.0.2.191");
  assert.equal(rows[2].broadcast, "");
  assert.equal(adapters({}).length, 0);
});

test("public, stale and unconnected addresses are excluded", () => {
  const { candidates } = require("./network.cjs");
  const row = { address:"192.168.10.3", cidr:"192.168.10.3/29", netmask:"255.255.255.248", broadcast:"192.168.10.7" };
  assert.deepEqual(candidates(row.cidr, [row]).sort(), ["192.168.10.1","192.168.10.2","192.168.10.4","192.168.10.5","192.168.10.6"]);
  assert.deepEqual(candidates(row.cidr, []), []);
  assert.deepEqual(candidates(row.cidr, [{...row, address:"192.0.2.1"}]), []);
});
