# Router discovery record

Status: **pending physical/router access**.

Complete this document using sanitized output from `scripts/router/read-only-discovery.rsc`. Do not store passwords, private keys, backup files, full exports, public IPs, serial numbers, or other secrets in Git.

| Item | Verified value |
| --- | --- |
| Router model | Pending |
| RouterOS version | Pending |
| Management address/port | Pending |
| WAN interface | Pending |
| Client LAN bridge/interface | Pending |
| LAN subnet | Pending |
| LAN gateway | Pending |
| DHCP server and pool | Pending |
| DNS configuration | Pending |
| Existing source NAT | Pending |
| Wi-Fi interfaces in LAN bridge | Pending |
| Existing HotSpot server/profile | Pending |
| REST API HTTPS availability | Pending |
| Dedicated API user created | Pending |

## Gate before configuration

- [ ] Trusted wired or out-of-band management path is available.
- [ ] Text export was created and downloaded.
- [ ] Encrypted binary backup was created and downloaded.
- [ ] Restore procedure and backup password storage were verified.
- [ ] WAN and client LAN were identified from actual routes/configuration.
- [ ] Existing DHCP, DNS, NAT, firewall, bridge, and HotSpot behavior were reviewed.
- [ ] Safe Mode is active for interactive changes.
- [ ] A separate client device is available for captive-portal testing.
