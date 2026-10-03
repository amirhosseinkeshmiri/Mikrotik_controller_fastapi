# MikroTik HotSpot apply template — intentionally guarded
# Do not remove the guard until docs/router/discovery.md is completed with
# verified values and a backup has been downloaded from the router.

:error "GUARD: discovery/topology values are not verified; no changes applied"

# After discovery, generate reviewed commands using only verified values.
# Never guess WAN, LAN bridge, gateway, pool, DNS, DHCP, or NAT settings.
# Managed objects must use these stable names/comments:
#   phase1-hotspot
#   phase1-hotspot-profile
#   managed-by=hotspot-manager
