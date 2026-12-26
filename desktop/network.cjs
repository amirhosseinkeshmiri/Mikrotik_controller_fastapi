"use strict";

const { networkInterfaces } = require("node:os");
const { execFile } = require("node:child_process");
const { promisify } = require("node:util");
const { join } = require("node:path");
const { isIPv4 } = require("node:net");

function adapters(entries = networkInterfaces()) {
  return Object.entries(entries).flatMap(([name, rows]) => (rows || [])
    .filter(row => row.family === "IPv4" && !row.internal && row.cidr)
    .map(({address, netmask, cidr}) => {
      const mask = netmask.split(".");
      const broadcast = address.split(".").map((octet, i) => Number(octet) | (255 ^ Number(mask[i]))).join(".");
      return { name, address, netmask, cidr, broadcast: Number(cidr.split("/")[1]) < 31 ? broadcast : "" };
    }));
}

const rule = "MikroTikHotSpotManager-MNDP-5678";
const powershell = join(process.env.SystemRoot || "C:\\Windows", "System32", "WindowsPowerShell", "v1.0", "powershell.exe");
async function run(script, timeout = 4500) {
  const { stdout } = await promisify(execFile)(powershell, [
    "-NoProfile", "-NonInteractive", "-EncodedCommand", Buffer.from(script, "utf16le").toString("base64"),
  ], { windowsHide: true, timeout });
  return stdout.trim();
}

async function inspect() {
  const rows = adapters();
  if (process.platform !== "win32") return { rows };
  try {
    const data = JSON.parse(await run(`
      $ErrorActionPreference = 'Stop'
      $items = @(Get-NetIPConfiguration | ForEach-Object {
        $config = $_
        foreach ($ip in $config.IPv4Address) {
          @{ip=$ip.IPAddress; gateway=$config.IPv4DefaultGateway.NextHop | Select-Object -First 1; profile=[string]$config.NetProfile.NetworkCategory}
        }
      })
      @{items=$items; rule=[bool](Get-NetFirewallRule -Name '${rule}' -ErrorAction SilentlyContinue | Where-Object Enabled -eq True)} | ConvertTo-Json -Compress -Depth 4
    `));
    for (const row of rows) {
      const item = data.items.find(entry => entry.ip === row.address);
      if (item && isIPv4(item.gateway || "")) row.gateway = item.gateway;
      row.profile = item?.profile;
    }
    return { rows, rule: data.rule };
  } catch { return { rows, unavailable: true }; }
}

// The renderer never supplies command text, program paths or firewall parameters.
async function allowDiscovery(program) {
  const literal = program.replaceAll("'", "''");
  const script = `$ErrorActionPreference='Stop'
    if (Get-NetFirewallRule -Name '${rule}' -ErrorAction SilentlyContinue) { throw "Rule already exists" }
    New-NetFirewallRule -Name '${rule}' -DisplayName 'MikroTik HotSpot Manager MNDP' -Program '${literal}' -Protocol UDP -LocalPort 5678 -RemoteAddress LocalSubnet -Direction Inbound -Action Allow -Profile Private | Out-Null`;
  const encoded = Buffer.from(script, "utf16le").toString("base64");
  await run(`$p = Start-Process -FilePath "$PSHOME\\powershell.exe" -Verb RunAs -Wait -PassThru -ArgumentList '-NoProfile -NonInteractive -EncodedCommand ${encoded}'; exit $p.ExitCode`, 60000);
}

// Only a directly attached RFC1918 range. No credentials, HTTP or redirects.
function candidates(cidr, rows = adapters()) {
  const local = rows.find(row => row.cidr === cidr);
  if (!local || !local.broadcast || !/^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)/.test(local.address)) return [];
  const parts = local.address.split(".");
  const start = Number(parts.pop());
  const mask = Math.max(0,Number(local.netmask.split(".").pop()));
  const base = start & mask;
  const count = (255 ^ mask) + 1;
  return Array.from({length: Math.min(count - 1, 32)}, (_, i) =>
    [...parts, base + ((start - base + i + 1) % count)].join("."))
    .filter(ip => ip !== local.broadcast && !(ip.endsWith(".0") && mask !== 0));
}

async function checkLocal(cidr, canceled) {
  const hosts = candidates(cidr);
  const hits = [];
  const until = Date.now() + 5000;
  while (hosts.length && !canceled() && Date.now() < until) {
    await Promise.all(hosts.splice(0, 4).map(host => new Promise(resolve => {
      const socket = require("node:net").connect({host, port:443, localAddress:cidr.split("/")[0]});
      const finish = () => { socket.destroy(); resolve(); };
      socket.setTimeout(500, finish);
      socket.once("error", finish);
      socket.once("connect", () => { hits.push(host); finish(); });
    })));
  }
  return canceled() ? [] : hits;
}

module.exports = { adapters, inspect, allowDiscovery, candidates, checkLocal };
