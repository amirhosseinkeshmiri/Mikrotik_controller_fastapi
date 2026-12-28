"""One authoritative source per row: measured Phase 04 intervals."""

import csv
import os
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from persiantools.jdatetime import JalaliDate

from accounting import stamp, zone_name
from display import size


def dates(mode, start, finish, persian):
    def read(text):
        y, m, d = map(int, text.replace("/", "-").split("-"))
        return JalaliDate(y, m, d).to_gregorian() if persian else date(y, m, d)

    first = read(start)
    if mode == 0:
        return first, first + timedelta(days=1)
    if mode == 1:
        first -= timedelta(days=(first.weekday() - (5 if persian else 0)) % 7)
        return first, first + timedelta(days=7)
    if mode in (2, 3):
        value = JalaliDate.to_jalali(first) if persian else first
        month = value.month if mode == 2 else 1

        def new(y, m):
            return JalaliDate(y, m, 1).to_gregorian() if persian else date(y, m, 1)

        return new(value.year, month), new(
            value.year + 1, 1
        ) if mode == 3 or month == 12 else new(value.year, month + 1)
    last = read(finish)
    if last < first:
        raise ValueError("range")
    return first, last + timedelta(days=1)


def label(day, persian):
    return (JalaliDate.to_jalali(day) if persian else day).isoformat()


@dataclass(frozen=True)
class Report:
    router: str
    account: int
    user: str
    closed: bool
    down: int | None
    up: int | None
    overlap: int
    quality: str
    last: str
    zone: str
    start: str
    end: str
    calendar: str

    @property
    def total(self):
        return None if self.down is None else self.down + self.up


def reader(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    return db


def choices(path):
    with closing(reader(path)) as db:
        return (
            zone_name(db),
            db.execute("SELECT id,identity FROM devices ORDER BY identity").fetchall(),
            db.execute(
                "SELECT device,id,name,closed FROM accounts ORDER BY name LIMIT 100001"
            ).fetchall(),
        )


def report(path, device, account, first, end, persian):
    with closing(reader(path)) as db:
        zone = zone_name(db)

        def utc(d):
            return stamp(datetime.combine(d, time.min, ZoneInfo(zone)))

        lo, hi = utc(first), utc(end)
        rows = []
        for uid, name, closed, opened, identity, dev, router in db.execute(
            """SELECT a.id,a.name,a.closed,a.opened,a.quality,d.id,d.identity
            FROM accounts a JOIN devices d ON a.device=d.id WHERE (? IS NULL OR a.device=?) AND (? IS NULL OR a.id=?)
             AND a.opened<? AND (a.closed IS NULL OR a.closed>?)""",
            (device, device, account, account, hi, lo),
        ):
            if len(rows) >= 100000:
                raise ValueError("limit")
            d = u = overlap = 0
            measured = False
            uncertain = identity == "identity" or bool(
                db.execute(
                    "SELECT 1 FROM coverage_events WHERE device=? AND at>=? AND at<? LIMIT 1",
                    (dev, lo, hi),
                ).fetchone()
            )
            incomplete = opened > lo or bool(closed and closed < hi)
            last = ""
            # Include the first complete checkpoint after the window to detect a straddling interval.
            bound = db.execute(
                "SELECT at FROM observations WHERE account=? AND at>=? AND down IS NOT NULL AND up IS NOT NULL ORDER BY at LIMIT 1",
                (uid, hi),
            ).fetchone()
            for at, down, up, q, begin, inc, out, iz in db.execute(
                """SELECT o.at,o.down,o.up,o.quality,b.at,i.down,i.up,coalesce(p.zone,i.zone)
            FROM observations o LEFT JOIN intervals i ON i.last=o.id LEFT JOIN period_keys p ON p.id=i.bucket LEFT JOIN observations b ON b.id=i.first
            WHERE o.account=? AND o.at>=? AND o.at<=? ORDER BY o.at""",
                (uid, lo, bound[0] if bound else hi),
            ):
                if at < hi:
                    if down is not None and up is not None:
                        last = at
                    if q in ("reset", "uncertain_reset", "decrease", "restore", "zone"):
                        uncertain = True
                    if q in ("gap", "missing"):
                        incomplete = True
                if not begin or begin >= hi or at <= lo:
                    continue
                if inc is None or out is None:
                    uncertain = True
                elif begin < lo or at > hi or iz != zone:
                    overlap += int(inc) + int(out)
                    uncertain = True
                else:
                    measured = True
                    d += int(inc)
                    u += int(out)
                    if q == "gap":
                        incomplete = True
            if not bound or bound[0] != hi:
                incomplete = True
            if not last:
                prior = db.execute(
                    "SELECT at FROM observations WHERE account=? AND at<? AND down IS NOT NULL AND up IS NOT NULL ORDER BY at DESC LIMIT 1",
                    (uid, hi),
                ).fetchone()
                last = prior[0] if prior else ""
            quality = (
                "uncertain"
                if uncertain
                else "partial"
                if incomplete or not measured
                else "exact"
            )
            rows.append(
                Report(
                    f"{router} #{dev}",
                    uid,
                    name,
                    bool(closed),
                    d if measured else None,
                    u if measured else None,
                    overlap,
                    quality,
                    last,
                    zone,
                    label(first, persian),
                    label(end - timedelta(days=1), persian),
                    "Jalali" if persian else "Gregorian",
                )
            )
        return rows


def totals(rows):
    known = [r for r in rows if r.total is not None]
    return (
        *[
            sum(getattr(r, k) for r in known) if known else None
            for k in ("down", "up", "total")
        ],
        sum(r.overlap for r in rows),
    )


def safe(value):
    s = str(value) if value is not None else ""
    if len(s) > 32000:
        raise ValueError("length")
    if s.lstrip().lstrip(" \t\r\n\v\f\ufeff\u200b").startswith(
        ("=", "+", "-", "@")
    ) or s.startswith(("\t", "\r", "\n")):
        return "'" + s
    return s


def output_rows(rows):
    yield [
        "Router",
        "Account ID",
        "User",
        "Closed",
        "From",
        "Through",
        "Zone",
        "Calendar",
        "Download B",
        "Upload B",
        "Total B",
        "Overlap B (excluded)",
        "Download",
        "Upload",
        "Total",
        "Coverage",
        "Last valid UTC",
    ]
    for r in rows:
        yield list(
            map(
                safe,
                [
                    r.router,
                    r.account,
                    r.user,
                    r.closed,
                    r.start,
                    r.end,
                    r.zone,
                    r.calendar,
                    r.down,
                    r.up,
                    r.total,
                    r.overlap,
                    size(r.down),
                    size(r.up),
                    size(r.total),
                    r.quality,
                    r.last,
                ],
            )
        )
    yield ["TOTAL", *([""] * 7), *[safe(x) for x in totals(rows)]]


def export(path, rows):
    if len(rows) > 100000 or path.suffix.lower() not in (".xlsx", ".csv"):
        raise ValueError
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        dest = Path(temp) / path.name
        if path.suffix.lower() == ".csv":
            with dest.open("w", encoding="utf-8-sig", newline="") as out:
                csv.writer(out).writerows(output_rows(rows))
        else:
            import xlsxwriter

            with xlsxwriter.Workbook(
                str(dest),
                {
                    "constant_memory": True,
                    "tmpdir": temp,
                    "strings_to_formulas": False,
                    "strings_to_urls": False,
                },
            ) as book:
                sheet = book.add_worksheet("HotSpot")
                bold = book.add_format({"bold": True, "bg_color": "#DCEBFA"})
                sheet.freeze_panes(1, 3)
                sheet.set_column(0, 16, 22)
                sheet.set_column(16, 16, 38)
                for i, row in enumerate(output_rows(rows)):
                    for j, v in enumerate(row):
                        if j in (8, 9, 10, 11) and v.isdigit() and len(v) <= 15:
                            sheet.write_number(i, j, int(v))
                        else:
                            sheet.write_string(i, j, v, bold if i == 0 else None)
        os.replace(dest, path)
