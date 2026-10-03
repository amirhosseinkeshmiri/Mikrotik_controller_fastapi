# Router backup and rollback

This procedure remains pending until the router is reachable.

## Before changes

1. Connect through a trusted local wired or out-of-band management path.
2. Keep a second RouterOS session open.
3. Enter Safe Mode.
4. Create a text export:

```routeros
/export file=before-hotspot-manager
```

5. Create an encrypted binary backup with a new password entered only on the router:

```routeros
/system backup save name=before-hotspot-manager encryption=aes-sha256 password=<ENTER_ON_ROUTER>
```

6. Download both files outside this repository and verify they are non-empty.
7. Record RouterOS version, device model, backup names, and storage location without recording the password in Git.

## Targeted rollback order

1. Disable only the newly created HotSpot server.
2. Verify LAN, DHCP, DNS, WAN, NAT, and management recovery.
3. Compare the current export with the pre-change export.
4. Remove only uniquely named project objects after verifying dependencies.
5. Use binary restore only when targeted recovery is impossible and a reliable local recovery path exists.

Never bulk-remove bridge, address, DHCP, DNS, firewall, NAT, HotSpot, profile, or user configuration.
