# MikroTik HotSpot Phase 1 Setup

## Current status

Hardware configuration and client verification are pending. At preparation time, `backend/.env` was absent and `192.168.88.1:443` was not reachable from the development machine. No RouterOS command in this document has been run against the router, and no router configuration has been changed.

Do not substitute guessed values into the commands below. First connect through a trusted management path, collect the read-only discovery output, and replace every angle-bracket placeholder with a verified value.

## Discovered topology

| Item | Value |
| --- | --- |
| RouterOS version | `<not detected>` |
| WAN interface | `<detected value>` |
| LAN bridge/interface | `<detected value>` |
| LAN subnet | `<detected value>` |
| LAN gateway | `<detected value>` |
| DHCP server/interface | `<detected value>` |
| DHCP client pool | `<detected value>` |
| DNS configuration | `<detected value>` |
| Existing source NAT | `<detected value>` |
| Client Wi-Fi bridge membership | `<detected value>` |
| HotSpot server | `<detected existing value or phase1-hotspot>` |
| HotSpot profile | `<detected existing value or phase1-hotspot-profile>` |
| HotSpot interface | `<verified client LAN bridge/interface>` |
| Authentication | Username/password from `/ip hotspot user`; no RADIUS |

The intended topology is the existing WAN feeding the router, with the HotSpot attached only to the existing client LAN bridge. Wired and Wi-Fi ports already belonging to that bridge remain in place. The WAN must never be added to that bridge or selected as the HotSpot interface.

## 1. Protect management access and take backups

Perform this work from a local wired connection or another verified management path. Keep a second RouterOS session open, and enter RouterOS Safe Mode with `Ctrl+X` or `F4` before making changes. Do not proceed unless the existing configuration can be recovered. Work in small batches because Safe Mode retains a limited change history.

Create a readable export before changing anything:

```routeros
/export file=before-hotspot-phase1
```

Optionally create a binary backup as well:

```routeros
/system backup save name=before-hotspot-phase1 encryption=aes-sha256 password=<BACKUP_ENCRYPTION_PASSWORD>
```

Download both files from the router and store them securely outside this repository. Exports can expose sensitive configuration, and binary backups contain sensitive configuration. RouterOS backups made without a password can be unencrypted, so retain the backup password securely outside Git.

An export is a reference/import script, not an automatic transactional rollback. A binary restore replaces the router configuration and reboots the device; use it only as a last resort from a reliable local or out-of-band management path and with a compatible RouterOS/device version.

## 2. Read-only discovery

Run these commands without changing configuration and record the required values in the topology table:

```routeros
/system resource print
/system package print

/interface print detail
/interface bridge print detail
/interface bridge port print detail

/ip address print detail
/ip pool print detail

/ip dhcp-server print detail
/ip dhcp-server network print detail

/ip dns print

/ip firewall nat print detail
/ip firewall filter print detail

/ip hotspot print detail
/ip hotspot profile print detail
/ip hotspot user print detail
/ip hotspot active print detail
/ip hotspot ip-binding print detail
/ip hotspot walled-garden print detail
/ip hotspot walled-garden ip print detail

/ip route print detail
```

For Wi-Fi, use the menu that exists on the installed RouterOS packages:

```routeros
/interface wifi print detail
/interface wireless print detail
```

It is normal for one of those Wi-Fi commands to be unavailable. Verify which client Wi-Fi interfaces are ports of the LAN bridge. Determine the WAN from the default route and upstream configuration—not from an assumed interface name.

Stop here and investigate before configuring HotSpot if any of these are unclear:

- which interface is WAN;
- which bridge/interface serves clients;
- whether the current DHCP server is working on that client interface;
- whether a HotSpot server already exists;
- whether the existing masquerade/source-NAT rule covers the LAN subnet.

## 3. Select the least-destructive setup path

If a working HotSpot already exists on the verified client LAN, do not create a duplicate. Inspect and adjust only the specific authentication setting that fails the requirements.

For a new HotSpot, prefer `/ip hotspot setup` only after filling in the discovered values. The expected answers are:

```text
HotSpot interface: <verified client LAN bridge/interface>
Local address: <existing LAN gateway/prefix>
Masquerade network: no, when working source NAT already exists
Address pool: <existing appropriate client pool, or none as justified by inspection>
Certificate: none, unless a valid certificate is already installed
SMTP server: 0.0.0.0
DNS servers: <existing verified DNS servers>
DNS name: <verified name, or blank for the initial test>
Local HotSpot user: phase1-test with a new temporary password
```

Review every prompt. Do not allow setup to replace an address, create a conflicting DHCP server, or add duplicate NAT when those services already work.

If interactive setup would recreate working network resources, add only the HotSpot profile and server explicitly. The following is a template, not a copy-and-paste command set:

```routeros
/ip hotspot profile add name=phase1-hotspot-profile hotspot-address=<LAN_GATEWAY> login-by=http-chap use-radius=no
/ip hotspot add name=phase1-hotspot interface=<LAN_INTERFACE> address-pool=none profile=phase1-hotspot-profile disabled=yes
```

Before enabling the server, print both new entries and confirm the interface and gateway. Then enable only that server:

```routeros
/ip hotspot profile print detail where name="phase1-hotspot-profile"
/ip hotspot print detail where name="phase1-hotspot"
/ip hotspot enable [find where name="phase1-hotspot"]
```

Do not add or change IP addresses, bridge ports, DHCP, DNS, firewall, or NAT merely to match this example. Keep trial, MAC authentication, RADIUS, and User Manager disabled. Use the default RouterOS HotSpot pages for Phase 1.

## 4. Create one temporary HotSpot user

Choose a strong, temporary password and enter it only in the RouterOS terminal. Never save it in this repository:

```routeros
/ip hotspot user add name=phase1-test password=<ENTER_TEMPORARY_PASSWORD_ON_ROUTER> server=phase1-hotspot
/ip hotspot user print detail where name="phase1-test"
```

This account must appear under `/ip hotspot user`. Do not create it under `/user`, which is reserved for RouterOS administrative access. Do not add byte limits, device limits, custom profiles, or RADIUS settings.

## 5. Verification procedure

Use a separate real phone or laptop as the client while retaining the management session.

1. Before login, join the existing client Wi-Fi/LAN and verify that DHCP supplies an address, gateway, and DNS information in the LAN subnet.
2. Verify that the router remains reachable, but ordinary Internet access is blocked. Open a plain HTTP site if captive-portal detection does not open automatically.
3. Confirm the default HotSpot login page loads.
4. Enter an invalid username and then an invalid password. Confirm both fail and Internet access remains blocked.
5. Log in as `phase1-test` with the temporary password and confirm Internet access works.
6. On RouterOS, inspect the session:

   ```routeros
   /ip hotspot active print detail where user="phase1-test"
   ```

   Record that `user`, `address`, `mac-address`, `uptime`, `server`, and `login-by` are present.
7. Test a disabled user. First terminate the active session so a previously authorized session cannot mask the result:

   ```routeros
   /ip hotspot active remove [find where user="phase1-test"]
   /ip hotspot user disable [find where name="phase1-test"]
   /ip hotspot user print detail where name="phase1-test"
   ```

   Confirm login fails and Internet remains blocked, then re-enable the user:

   ```routeros
   /ip hotspot user enable [find where name="phase1-test"]
   ```

8. Log in successfully again and use the default portal logout action. Confirm ordinary Internet access is blocked afterward and login is required again.
9. Log in once more, then verify administrator-initiated logout:

   ```routeros
   /ip hotspot active remove [find where user="phase1-test"]
   ```

10. Confirm WAN access, LAN/Wi-Fi, DHCP, DNS, NAT, and router management access still behave as they did before the change.

Do not regard a missing automatic captive-portal popup by itself as a failure. Verify actual unauthenticated Internet blocking and manually open an HTTP URL.

## 6. Rollback and recovery

If client connectivity or management becomes unstable, disable only the newly created HotSpot server first:

```routeros
/ip hotspot disable [find where name="phase1-hotspot"]
```

Verify that the pre-existing LAN, DHCP, WAN, NAT, and management access recover. If explicit setup was used and the new objects are no longer needed, remove only the uniquely named Phase 1 objects after confirming the names and dependencies:

```routeros
/ip hotspot user remove [find where name="phase1-test"]
/ip hotspot remove [find where name="phase1-hotspot"]
/ip hotspot profile remove [find where name="phase1-hotspot-profile"]
```

Do not bulk-remove HotSpot, firewall, NAT, DHCP, bridge, or address entries. If interactive setup created additional objects, compare `/export` output with `before-hotspot-phase1` and review each difference before removing anything. If management is lost entirely, recover through MAC WinBox, a local console, or another verified out-of-band path. Use the binary backup only when targeted recovery is not possible.

## Commands used during preparation

No RouterOS commands were executed because the router was unavailable. The application health check returned `mikrotik: disconnected`, and a read-only HTTPS connection attempt to `192.168.88.1:443` failed. These results do not establish whether the router itself is offline, uses a different address/port, or simply lacks local routing from the development machine.

## Known limitations

- Router topology, RouterOS version, and existing HotSpot state have not been discovered.
- No router backup has been created from this workspace.
- No HotSpot server or temporary user has been created.
- Unauthenticated blocking, valid and invalid login, disabled-user behavior, logout, active-session fields, and preservation of WAN/LAN management require real-router and real-client testing.
- The default RouterOS login pages are intentionally retained.
- Device limits, traffic quotas, usage history, custom portal design, RADIUS, User Manager, and application APIs are outside Phase 1.

## RouterOS references

- [HotSpot captive portal](https://help.mikrotik.com/docs/spaces/ROS/pages/56459266/HotSpot+-+Captive+portal)
- [Configuration management and Safe Mode](https://help.mikrotik.com/docs/spaces/ROS/pages/328155/Configuration+Management)
- [Binary backup and restore](https://help.mikrotik.com/docs/spaces/ROS/pages/40992852/Backup)
