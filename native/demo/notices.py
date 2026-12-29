"""Bundle license texts from the build environment, including the Qt notices."""

from importlib.metadata import distributions
from pathlib import Path
import shutil
import sys
import sysconfig

root = Path("dist/HotSpotManager")
dest = root / "Notices"
shutil.copytree("notices", dest, dirs_exist_ok=True)
shutil.copy("fonts/OFL.txt", dest)
license_path = next(
    p
    for p in (
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(sysconfig.get_path("stdlib")) / "LICENSE.txt",
        Path("/usr/share/doc/python3.12/copyright"),
    )
    if p.exists()
)
shutil.copy(license_path, dest / "Python.txt")
with (dest / "THIRD-PARTY.txt").open("w", encoding="utf8") as out:
    print(
        "Qt, PySide6 and Shiboken use LGPLv3 dynamic libraries. Replacement and reverse engineering to debug modifications are permitted. Sources by version at https://download.qt.io/official_releases/qt/ and https://download.qt.io/official_releases/QtForPython/ . SQLite 3.55.0 public domain. AppImage type2-runtime MIT, https://github.com/AppImage/type2-runtime . Build environment (including build tools):",
        sys.version,
        file=out,
    )
    for d in distributions():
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
    for lib in root.rglob("*.so*"):
        print(lib.relative_to(root), file=out)
        for system in (
            Path("/usr/lib/x86_64-linux-gnu") / lib.name,
            Path("/lib/x86_64-linux-gnu") / lib.name,
        ):
            if system.exists():
                for listing in Path("/var/lib/dpkg/info").glob("*.list"):
                    if str(system) in listing.read_text(errors="ignore").splitlines():
                        pkg = listing.name.split(":")[0].removesuffix(".list")
                        source = Path("/usr/share/doc") / pkg / "copyright"
                        if source.is_file():
                            shutil.copy(source, dest / (pkg + "-copyright"))
                        break
                break
