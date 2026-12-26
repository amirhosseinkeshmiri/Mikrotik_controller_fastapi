"""Parse unauthenticated MikroTik neighbor advertisements."""

import asyncio
import socket
from ipaddress import IPv4Interface

FIELDS = {5: "identity", 7: "version", 8: "platform", 12: "board"}


def parse_neighbor(packet: bytes, address: str) -> dict[str, str] | None:
    if not 4 <= len(packet) <= 4096 or packet[:2] != b"\0\0":
        return None
    result = {"address": address}
    offset = 4
    while offset < len(packet):
        if offset + 4 > len(packet):
            return None
        kind = int.from_bytes(packet[offset:offset + 2], "big")
        length = int.from_bytes(packet[offset + 2:offset + 4], "big")
        offset += 4
        if offset + length > len(packet):
            return None
        value = packet[offset:offset + length]
        offset += length
        if kind == 1 and length == 6 and any(value):
            result["mac"] = value.hex(":").upper()
        elif kind in FIELDS:
            result[FIELDS[kind]] = value[:256].decode("utf-8", errors="replace")
    return result if "mac" in result else None


async def discover_neighbors(seconds: float = 6, interfaces=(), *, stats=None, bind="0.0.0.0", port=5678,
                             limited="255.255.255.255") -> list[dict[str, str]]:
    loop = asyncio.get_running_loop()
    discovered = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.bind((bind, port))
        if stats is None:
            stats = {}
        stats.update(bound=True, sent=[], received=0, valid=0, errors=[])
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        destinations = {limited}
        for cidr in interfaces:
            try:
                network = IPv4Interface(cidr).network
                if network.prefixlen < 31:
                    destinations.add(str(network.broadcast_address))
            except ValueError:
                continue
        listener.setblocking(False)
        for destination in sorted(destinations):
            try:
                # MAC-Telnet src/mndp.c: mndp_request, four zero octets.
                listener.sendto(b"\0" * 4, (destination, port))
                stats["sent"].append(destination)
            except OSError as exc:
                stats["errors"].append([destination, exc.errno])
        try:
            async with asyncio.timeout(seconds):
                while len(discovered) < 256:
                    try:
                        packet, peer = await loop.sock_recvfrom(listener, 65535)
                    except OSError as exc:
                        stats["errors"].append(["receive", exc.errno])
                        if exc.errno not in (10054, 10040) or len(stats["errors"]) > 64:
                            break
                        continue
                    stats["received"] += 1
                    result = parse_neighbor(packet, peer[0])
                    if result:
                        stats["valid"] += 1
                        discovered[result["mac"]] = result
        except TimeoutError:
            pass
    return list(discovered.values())
