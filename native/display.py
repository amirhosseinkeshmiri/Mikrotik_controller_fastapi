from hotspot import Status

UNKNOWN = "—"


def size(n):
    if n is None:
        return UNKNOWN
    unit = 0
    while unit < 6 and n >= 1024 ** (unit + 1):
        unit += 1
    scale = 1024**unit
    return (
        f"{n} B"
        if not unit
        else f"{n / scale:.2f} " + ("B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB")[unit]
    )


def elapsed(n):
    if n is None:
        return UNKNOWN
    h, r = divmod(n, 3600)
    return f"{h:02d}:{r // 60:02d}:{r % 60:02d}"


def quota(limit, used):
    if limit is None:
        return UNKNOWN, UNKNOWN, UNKNOWN
    if limit == 0:
        return "∞", "∞", UNKNOWN
    if used is None:
        return size(limit), UNKNOWN, UNKNOWN
    return size(limit), size(max(0, limit - used)), f"{100 * used / limit:.2f}%"


def limit_cells(u, en):
    labels = ("Total", "Down", "Up") if en else ("کل", "دانلود", "آپلود")
    items = [
        (u.limits.total, u.traffic.total),
        (u.limits.download, u.traffic.download),
        (u.limits.upload, u.traffic.upload),
    ]
    return [
        "  |  ".join(f"{label} {val}" for label, val in zip(labels, col))
        for col in zip(*(quota(*item) for item in items))
    ]


def user_cells(u, stamp, en):
    status = (
        ("Offline", "Online", "Unknown") if en else ("آفلاین", "آنلاین", "نامشخص")
    )[u.status.value]
    access = (
        ("Enabled", "Disabled", "Unknown") if en else ("فعال", "غیرفعال", "نامشخص")
    )[u.access.value]

    def addresses(key):
        if not u.sessions:
            return getattr(u, key)
        return ", ".join(dict.fromkeys(getattr(s, key) or UNKNOWN for s in u.sessions))

    times = ", ".join(elapsed(s.uptime) for s in u.sessions)
    t = u.traffic
    cells = [
        u.name,
        u.profile.name if u.profile else None,
        status,
        access,
        addresses("ip"),
        addresses("mac"),
        size(t.download),
        size(t.upload),
        size(t.total),
        *limit_cells(u, en),
        u.profile.speed if u.profile else None,
        times,
        stamp,
        u.server,
    ]
    limit = u.limits.total
    numeric = {
        2: None if u.status == Status.UNKNOWN else u.status == Status.ONLINE,
        3: u.access.value,
        6: t.download,
        7: t.upload,
        8: t.total,
        9: limit,
        10: max(0, limit - t.total) if limit and t.total is not None else None,
        11: 100 * t.total / limit if limit and t.total is not None else None,
        13: max((s.uptime for s in u.sessions if s.uptime is not None), default=None),
    }
    return cells, numeric


def session_cells(s):
    t = s.traffic
    return [
        s.user,
        s.id,
        s.server,
        s.ip,
        s.mac,
        elapsed(s.uptime),
        elapsed(s.idle),
        size(t.download),
        size(t.upload),
        size(t.total),
        elapsed(s.left),
    ], {5: s.uptime, 6: s.idle, 7: t.download, 8: t.upload, 9: t.total, 10: s.left}
