#!/usr/bin/env bash
# Run from native/ in a clean build directory on Ubuntu 24.04 x86-64.
set -euo pipefail
export LC_ALL=C.UTF-8
out=$PWD/demo-out
mkdir -p "$out" release
app=$PWD/dist/HotSpotManager
[[ -x $app/HotSpotManager ]] || bash demo/freeze.sh
cd "$out"
if ! test -s sqlite.zip; then
  curl -fsSL --retry 3 --max-time 100 https://sqlite.org/2026/sqlite-amalgamation-3550000.zip -o sqlite.zip
fi
test "$(openssl dgst -sha3-256 -r sqlite.zip | cut -d' ' -f1)" = d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214
unzip -op sqlite.zip '*/sqlite3.c' > sqlite3.c
gcc -O2 -fPIC -shared -pthread -DSQLITE_THREADSAFE=1 -DSQLITE_ENABLE_COLUMN_METADATA -DSQLITE_ENABLE_FTS5 -DSQLITE_ENABLE_DBSTAT_VTAB -DSQLITE_ENABLE_RTREE -Wl,-soname,libsqlite3.so.0 -o libsqlite3.so.0 sqlite3.c -ldl -lm
install -m755 libsqlite3.so.0 "$app/_internal/libsqlite3.so.0"
if ! test -s runtime; then
  curl -fsSL --retry 3 --max-time 90 https://api.github.com/repos/AppImage/type2-runtime/releases/assets/657374641 -H 'Accept: application/octet-stream' -o runtime
fi
echo '617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46  runtime' | sha256sum -c -
cd ..
python demo/notices.py
# Resolve the bundled SQLite before executing the tests. Do not patch host files.
LD_LIBRARY_PATH="$app/_internal" python -c 'import sqlite3; assert sqlite3.sqlite_version=="3.55.0", sqlite3.sqlite_version'
QT_QPA_PLATFORM=offscreen "$app/HotSpotManager" --smoke
cd "$out"
base=MikroTik-HotSpot-Manager-Demo-Linux
id=hotspot-manager-v2
mkdir -p AppDir/usr/{bin,share/applications,share/icons/hicolor/256x256/apps}
cp -a "$app" AppDir/usr/libexec
convert '../hotspot.ico[0]' -resize 256x256 -depth 8 "AppDir/$id.png"
cp "AppDir/$id.png" "AppDir/usr/share/icons/hicolor/256x256/apps/$id.png"
ln -sf "$id.png" AppDir/.DirIcon
cat > "AppDir/$id.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=MikroTik HotSpot Manager
Name[fa]=مدیریت هات‌اسپات میکروتیک
Exec=$id
Icon=$id
Terminal=false
Categories=Network;
StartupNotify=true
DESKTOP
desktop-file-validate "AppDir/$id.desktop"
cp "AppDir/$id.desktop" AppDir/usr/share/applications/
cat > AppDir/AppRun <<'RUN'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/usr/libexec/HotSpotManager" "$@"
RUN
chmod 755 AppDir/AppRun
ln -sf ../libexec/HotSpotManager AppDir/usr/bin/$id
img=../release/$base-x64.AppImage
mksquashfs AppDir "$img" -noappend -all-root -comp zstd -offset "$(stat -c%s runtime)" -no-progress -processors 2
dd if=runtime of="$img" conv=notrunc status=none
chmod 755 "$img"
mkdir -p deb/DEBIAN deb/usr/{bin,lib,share}
cp -a AppDir/usr/share/. deb/usr/share/
cp -a AppDir/usr/libexec deb/usr/lib/$id
ln -sf ../lib/$id/HotSpotManager deb/usr/bin/$id
cat > deb/DEBIAN/control <<CONTROL
Package: $id
Version: 2.0.0~rc.2-1+demo.${GITHUB_RUN_NUMBER:-1}.${GITHUB_RUN_ATTEMPT:-1}
Architecture: amd64
Maintainer: HotSpot Manager <amirhosseinkeshmiri@users.noreply.github.com>
Depends: libc6 (>= 2.39), libgl1, libegl1, libx11-6, libx11-xcb1, libxcb1, libxkbcommon0, libxkbcommon-x11-0, libxcb-cursor0, libfontconfig1, libglib2.0-0t64, ca-certificates
Recommends: gnome-keyring
Description: MikroTik HotSpot Manager 2.0.0-rc.2
 Native HotSpot desktop and local accounting. Private testing channel.
CONTROL
dpkg-deb --root-owner-group -Zxz -z4 --build deb "../release/$base-amd64.deb"
QT_QPA_PLATFORM=offscreen "$img" --appimage-extract-and-run --smoke
QT_QPA_PLATFORM=offscreen deb/usr/bin/$id --smoke
