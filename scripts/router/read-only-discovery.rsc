# MikroTik read-only discovery
# Run in a trusted RouterOS terminal before any configuration change.
# This script does not create, update, disable, enable, or remove resources.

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

# One of these menus may be unavailable depending on installed packages.
/interface wifi print detail
/interface wireless print detail
