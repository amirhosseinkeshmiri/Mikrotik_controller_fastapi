"""Generate the notice inventory and an exact uninstall file list on the build host."""

import importlib.metadata as md
from pathlib import Path
import shutil, sys, ssl, sqlite3

root = Path("dist/HotSpotManager")
dest = root / "Notices"
shutil.copytree("notices", dest, dirs_exist_ok=True)
shutil.copy("fonts/OFL.txt", dest)
shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", dest / "Python.txt")
with (dest / "THIRD-PARTY.txt").open("w", encoding="utf8") as out:
    print(
        "Qt, PySide6 and Shiboken are dynamically linked under LGPLv3. Replacement and reverse engineering for debugging modifications are permitted. See GPL-3 and LGPL-3. Corresponding sources by version: https://download.qt.io/official_releases/qt/ and https://download.qt.io/official_releases/QtForPython/ . Vazirmatn: OFL.txt. SQLite public domain. Build environment inventory includes build tools.",
        sys.version,
        ssl.OPENSSL_VERSION,
        "Build Python SQLite "
        + sqlite3.sqlite_version
        + " | Packaged SQLite 3.55.0 (https://sqlite.org/2026/sqlite-dll-win-x64-3550000.zip)",
        file=out,
    )
    for d in md.distributions():
        name = d.metadata["Name"]
        print(
            name,
            d.version,
            d.metadata.get("License-Expression") or d.metadata.get("License", ""),
            file=out,
        )
        for f in d.files or []:
            if (
                ".dist-info/" in str(f)
                and f.name.lower().startswith(
                    ("license", "copying", "notice", "copyright")
                )
                and f.locate().is_file()
            ):
                shutil.copy(
                    f.locate(),
                    dest
                    / (name + "-" + str(f).split(".dist-info/")[1].replace("/", "-")),
                )
    for dll in root.rglob("*.dll"):
        print(dll.relative_to(root), file=out)
with open("remove.nsh", "w", encoding="utf8") as f:
    for path in sorted(root.rglob("*"), key=lambda p: -len(p.parts)):
        op = "RMDir" if path.is_dir() else "Delete"
        print(
            op,
            '"$INSTDIR\\' + str(path.relative_to(root)).replace("$", "$$") + '"',
            file=f,
        )
