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


async def discover_neighbors(seconds: float = 3, interfaces=()) -> list[dict[str, str]]:
    loop = asyncio.get_running_loop()
    discovered = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.bind(("0.0.0.0", 5678))
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        destinations = {"255.255.255.255"}
        for cidr in interfaces:
            try:
                network = IPv4Interface(cidr).network
                if network.prefixlen < 31:
                    destinations.add(str(network.broadcast_address))
            except ValueError:
                continue
        for destination in destinations:
            try:
                listener.sendto(b"\0" * 4, (destination, 5678))
            except OSError:
                continue
        listener.setblocking(False)
        try:
            async with asyncio.timeout(seconds):
                while len(discovered) < 256:
                    packet, peer = await loop.sock_recvfrom(listener, 4097)
                    result = parse_neighbor(packet, peer[0])
                    if result:
                        discovered[result["mac"]] = result
        except TimeoutError:
            pass
    return list(discovered.values())
