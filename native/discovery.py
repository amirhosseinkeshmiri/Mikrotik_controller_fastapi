"""MNDP over Qt Network. No GUI or application imports."""
from datetime import datetime, timezone
from ipaddress import ip_address
from struct import unpack_from
import sys
import time

from PySide6.QtNetwork import QHostAddress, QNetworkDatagram, QNetworkInterface, QUdpSocket

PORT = 5678
TEXT = {5: "identity", 7: "version", 8: "platform", 12: "board"}


def parse(data, peer):
    if not 4 < len(data) <= 8192:
        return
    row = {}
    addresses = []
    pos = 4
    while pos < len(data):
        if len(data) - pos < 4:
            return
        kind, size = unpack_from(">HH", data, pos)
        pos += 4
        if size > len(data) - pos:
            return
        value = data[pos:pos + size]
        pos += size
        if kind == 1:
            if size != 6 or not any(value) or value[0] & 1 or "mac" in row:
                return
            row["mac"] = value.hex(":").upper()
        elif kind in TEXT:
            row[TEXT[kind]] = "".join(c for c in value[:256].decode("utf8", "replace")
                                       if c.isprintable())
        elif kind == 10 and size == 4:
            row["uptime"] = str(int.from_bytes(value, "little"))
        elif (kind, size) in ((15, 16), (17, 4)):
            addr = ip_address(value)
            if not addr.is_unspecified and not addr.is_multicast and len(addresses) < 16:
                addresses.append(str(addr))
    if "mac" in row:
        row["ip"] = ", ".join(dict.fromkeys(([peer] if peer != "0.0.0.0" else []) + addresses))
        row["seen"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        return row


def adapters():
    result = []
    flags = QNetworkInterface.InterfaceFlag
    for nic in QNetworkInterface.allInterfaces():
        f = nic.flags()
        if not (f & flags.IsUp and f & flags.CanBroadcast) or f & flags.IsLoopBack:
            continue
        for entry in nic.addressEntries():
            if entry.ip().protocol() == QUdpSocket.IPv4Protocol and 0 <= entry.prefixLength() < 31:
                result.append((nic.index(), nic.humanReadableName(), entry.ip().toString(),
                               entry.broadcast().toString()))
    return result


def discover(adapter, stop, update, active=True, factory=QUdpSocket):
    index, _, source, broadcast = adapter
    sock = factory()
    rows = {}
    stats = dict(os=sys.platform, frozen=bool(getattr(sys, "frozen", False)),
                 interface=index, port=PORT, active=active, sent=[], received=0,
                 rejected=0, other_interface=0, unscoped=0, errors=[])
    start = time.monotonic()
    last = start
    try:
        if not sock.bind(QHostAddress.AnyIPv4, PORT, QUdpSocket.DontShareAddress):
            stats["errors"].append("bind/" + sock.error().name)
            return
        if active:
            for dest, label in ((broadcast, "directed"), ("255.255.255.255", "limited")):
                if not dest or stop.is_set():
                    continue
                packet = QNetworkDatagram(bytes(4), QHostAddress(dest), PORT)
                packet.setInterfaceIndex(index)
                packet.setSender(QHostAddress(source), PORT)
                if sock.writeDatagram(packet) == 4:
                    stats["sent"].append(label)
                else:
                    stats["errors"].append(label + "/" + sock.error().name)
        while not stop.is_set():
            if sock.hasPendingDatagrams() or sock.waitForReadyRead(100):
                packet = sock.receiveDatagram()
                if not packet.isValid():
                    stats["errors"].append("receive/" + sock.error().name)
                    break
                stats["received"] += 1
                if packet.interfaceIndex() not in (0, index):
                    stats["other_interface"] += 1
                elif not packet.interfaceIndex():
                    stats["unscoped"] += 1
                else:
                    row = parse(bytes(packet.data()), packet.senderAddress().toString())
                    if row and (row["mac"] in rows or len(rows) < 256):
                        if not rows:stats["first_ms"]=round((time.monotonic()-start)*1000)
                        rows[row["mac"]] = row
                    else:
                        stats["rejected"] += 1
            elif sock.error() != QUdpSocket.SocketTimeoutError:
                stats["errors"].append("wait/" + sock.error().name)
                break
            if time.monotonic() - last >= .5:
                last = time.monotonic()
                stats["seconds"] = round(last - start, 1)
                update(rows.copy(), dict(stats,errors=stats["errors"].copy()))
    except OSError as exc:
        stats["errors"].append(f"os/{exc.errno}")
    finally:
        sock.close()
        stats["seconds"] = round(time.monotonic() - start, 1)
        update(rows.copy(), stats)
