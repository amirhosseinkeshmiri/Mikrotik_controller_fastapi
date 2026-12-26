"""Verify the frozen backend protocol against disposable data."""
import json
import os
import secrets
import socket
import time
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

root = Path(__file__).resolve().parents[1]
frontend = Path(os.environ.get("DESKTOP_TEST_EXPORT", root / "frontend" / "out")).resolve()
command = [str(Path(sys.argv[1]).resolve())] if len(sys.argv) > 1 else [
    sys.executable, "-m", "app.desktop_entry",
]

with tempfile.TemporaryDirectory() as data:
    token = secrets.token_hex(32)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    proc = subprocess.Popen(
        command, cwd=root / "backend", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    try:
        proc.stdin.write(json.dumps({
            "token": token, "data": data, "loopbackSmoke": port, "frontend": str(frontend),
        }) + "\n")
        proc.stdin.flush()
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                ready = json.loads(pool.submit(proc.stdout.readline).result(timeout=25))
            except BaseException:
                proc.kill()
                raise
        assert ready["event"] == "ready"
        origin = f"http://127.0.0.1:{ready['port']}"

        def verify(path, expected, headers=None):
            try:
                with urlopen(Request(origin + path, headers=headers or {}), timeout=5) as response:
                    assert response.status == expected
                    return response.read()
            except HTTPError as error:
                assert error.code == expected

        headers = {"X-Desktop-Launch": token}
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(verify, "/api/desktop/udp-smoke", 200, headers)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
                for _ in range(10):
                    time.sleep(0.06)
                    peer.sendto(bytes.fromhex("0000000100010006001122334455"), ("127.0.0.1", port))
            result = json.loads(future.result(timeout=5))
            assert result["count"] == 1 and result["stats"]["valid"] >= 1
            assert result["stats"]["sent"] == ["127.0.0.1"]
        assert verify("/", 200)
        assert verify("/users", 200) == verify("/users", 200)
        verify("/missing-page", 404)
        asset = next((frontend / "_next" / "static").rglob("*.js"))
        verify("/" + asset.relative_to(frontend).as_posix(), 200)
        verify("/api/dashboard", 401)
        verify("/api/desktop/neighbors", 401)
        verify("/api/desktop/connect", 401)
        verify("/api/dashboard", 403, {**headers, "Origin": "https://invalid.example"})
        verify("/api/dashboard", 400, {**headers, "Host": "invalid.example"})
        assert json.loads(verify("/api/dashboard", 200, headers))["total_users"] == 0
        assert json.loads(verify("/api/users", 200, headers)) == []
        assert Path(data, "desktop-demo.sqlite3").is_file()
        proc.stdin.close()
        assert proc.wait(timeout=8) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
print("Desktop HTTP, export, SQLite and parent-EOF shutdown passed")
