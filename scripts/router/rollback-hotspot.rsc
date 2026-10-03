# MikroTik rollback template — intentionally guarded
# Rollback commands must be generated only after read-only discovery and
# comparison with the downloaded pre-change export.

:error "GUARD: rollback target names are not verified; no changes applied"

# Preferred first recovery action after verification:
# /ip hotspot disable [find where name="phase1-hotspot"]
#
# Remove only uniquely named objects created by this project, and only after
# confirming their names and dependencies. Never bulk-remove firewall, NAT,
# DHCP, bridge, address, HotSpot, or user entries.
