import asyncio

import pytest

from app.services import mndp
from app.services.mndp import parse_neighbor


def tlv(kind, value):
    return kind.to_bytes(2, "big") + len(value).to_bytes(2, "big") + value


def test_neighbor_fields_and_unknown_tlv():
    packet = b"\0\0\0\1" + b"".join([
        tlv(1, bytes.fromhex("001122334455")),
        tlv(5, b"lab"),
        tlv(7, b"7.23"),
        tlv(8, b"MikroTik"),
        tlv(12, b"test-board"),
        tlv(500, b"ignored"),
    ])
    assert parse_neighbor(packet, "192.0.2.1") == {
        "address": "192.0.2.1", "mac": "00:11:22:33:44:55",
        "identity": "lab", "version": "7.23", "platform": "MikroTik",
        "board": "test-board",
    }
    assert parse_neighbor(packet[:-1], "192.0.2.1") is None


def test_invalid_header_missing_mac_and_oversized_packet():
    for packet in (b"", b"bad!", b"\0" * 4097, b"\0" * 4 + tlv(5, b"lab")):
        assert parse_neighbor(packet, "192.0.2.1") is None


@pytest.mark.asyncio
async def test_refresh_broadcasts_per_subnet_and_deduplicates(monkeypatch):
    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def bind(self, address):
            assert address == ("0.0.0.0", 5678)

        def setsockopt(self, *_):
            pass

        def setblocking(self, _):
            pass

        def sendto(self, packet, address):
            assert packet == b"\0" * 4
            destinations.add(address)

    destinations = set()
    packet = b"\0" * 4 + tlv(1, bytes.fromhex("001122334455"))
    replies = iter([(packet, ("192.0.2.3", 5678)), (packet, ("192.0.2.3", 5678))])

    async def receive(*_):
        response = next(replies, None)
        if response is None:
            await asyncio.Event().wait()
        return response

    monkeypatch.setattr(mndp.socket, "socket", lambda *_: Socket())
    monkeypatch.setattr(asyncio.get_running_loop(), "sock_recvfrom", receive)
    result = await mndp.discover_neighbors(0.01, ["192.0.2.7/24", "bad", "198.51.100.1/32"])
    assert destinations == {("192.0.2.255", 5678), ("255.255.255.255", 5678)}
    assert result == [{"address": "192.0.2.3", "mac": "00:11:22:33:44:55"}]
